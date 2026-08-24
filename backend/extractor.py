import os
import base64
import json
import re
import logging
from typing import List, Optional
import fitz  # PyMuPDF
from PIL import Image
import io
import ollama
from ollama import AsyncClient

import config
from models import ExtractedRegistrationData

logger = logging.getLogger(__name__)

def pdf_page_to_png_bytes(pdf_path: str, page_number: int = 0, dpi: int = 150) -> bytes:
    """Renders a specific page of a PDF file to PNG bytes."""
    try:
        doc = fitz.open(pdf_path)
        if page_number >= len(doc):
            raise ValueError(f"Page number {page_number} is out of range for PDF {pdf_path} (total pages: {len(doc)})")
        
        page = doc.load_page(page_number)
        zoom = dpi / 72  # 72 is default PDF resolution
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        png_bytes = pix.tobytes("png")
        doc.close()
        return png_bytes
    except Exception as e:
        logger.error(f"Failed to convert PDF page {page_number} to PNG: {e}")
        raise

def resize_image_bytes(image_bytes: bytes, max_dim: int = 1024) -> bytes:
    """Resizes an image (keeping aspect ratio) so its max dimension is max_dim."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.thumbnail((max_dim, max_dim))
        out_buf = io.BytesIO()
        img.save(out_buf, format="PNG")
        return out_buf.getvalue()
    except Exception as e:
        logger.warning(f"Failed to resize image: {e}. Using original.")
        return image_bytes

def get_image_bytes(file_path: str) -> bytes:
    """Reads an image file or renders the first page of a PDF, returning PNG bytes."""
    ext = os.path.splitext(file_path.lower())[1]
    if ext == ".pdf":
        try:
            doc = fitz.open(file_path)
            page_count = len(doc)
            doc.close()
            if page_count > config.PDF_MAX_PAGES:
                raise ValueError(
                    f"PDF contains {page_count} pages, which exceeds the configured maximum limit of {config.PDF_MAX_PAGES} pages."
                )
        except Exception as e:
            if "exceeds the configured maximum limit" in str(e):
                raise
            logger.error(f"Failed to inspect PDF page count: {e}")
            raise ValueError(f"Failed to read PDF structure: {str(e)}")
            
        img_bytes = pdf_page_to_png_bytes(file_path, page_number=0)
    elif ext in config.SUPPORTED_IMAGE_EXTENSIONS:
        with open(file_path, "rb") as f:
            img_bytes = f.read()
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return resize_image_bytes(img_bytes, max_dim=1024)


def clean_json_string(text: str) -> str:
    """Cleans Ollama response content to extract clean JSON."""
    text = text.strip()
    # Check for markdown code blocks
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        return match.group(1).strip()
    return text

async def extract_registration_data(
    file_path: str, 
    model_name: str = config.OLLAMA_MODEL, 
    host: str = config.OLLAMA_HOST
) -> ExtractedRegistrationData:
    """
    Reads the document, converts it to base64, queries Ollama vision model, 
    and validates the extracted JSON structure against ExtractedRegistrationData schema.
    """
    logger.info(f"Extracting data from {file_path} using model {model_name}...")
    
    # 1. Prepare image bytes and base64
    image_bytes = get_image_bytes(file_path)
    base64_str = base64.b64encode(image_bytes).decode("utf-8")
    
    # 2. Formulate Prompt
    prompt = (
        "You are an expert OCR, translation, and transliteration system for registration forms.\n"
        "The attached image contains a scanned registration form that may be handwritten in "
        "Hindi, Marathi, or English. Your goal is to extract the details, translate and transliterate "
        "them into English. Follow these instructions strictly:\n"
        "1. Extract all personal names, address lines, states, and cities, transliterating Devanagari/Hindi/Marathi script "
        "accurately to English. Names and address lines MUST be output in English. For example:\n"
        "   - 'नाम (Name)': 'विश्वजीत' -> 'Vishwajeet', 'महादेव' -> 'Mahadev', 'बंडगर' -> 'Bandgar'\n"
        "   - 'पता (Address)': 'मुक्ताई निवास, मेंढगुळे प्लॉट, पंचशीलनगर' -> 'Muktai Nivas, Mendhgule Plot, Panchsheel Nagar'\n"
        "   - 'गाँव / शहर': 'सांगली' -> 'Sangli'\n"
        "   - 'जिला': 'सांगली' -> 'Sangli'\n"
        "   - 'राज्य': 'महाराष्ट्र' -> 'Maharashtra'\n"
        "   - 'मातृभाषा': 'मराठी' -> 'Marathi'\n"
        "   - 'सत्यमुख का नाम': 'संतोष माळी' -> 'Santosh Mali'\n"
        "2. Parse birth date carefully. Under 'जन्म तारीख', the value is '12-10-2006' (Day: 12, Month: 10, Year: 2006). DO NOT confuse it with 'उम्र' (Age) which is '19'.\n"
        "3. Translate Hindi/Marathi common words to English (e.g. 'पुरुष' -> 'Male', 'अविवाहित' -> 'Unmarried', 'हाँ' -> 'Yes', 'डिप्लोमा' -> 'Diploma').\n"
        "4. Parse the information and map it into the JSON structure provided below. Do not invent keys. Keep field values clean. Set missing fields to null.\n"
        "5. CRITICAL: Every single value in the returned JSON object MUST contain ONLY English characters (ASCII/Latin letters). "
        "Absolutely no Devanagari or other non-English characters are allowed in any field value.\n"
        "6. Respond ONLY with the raw JSON object conforming EXACTLY to the following structure:\n"
        "{\n"
        "  \"personal_details\": {\n"
        "    \"first_name\": \"...\",\n"
        "    \"middle_name\": \"...\",\n"
        "    \"last_name\": \"...\",\n"
        "    \"gender\": \"...\",\n"
        "    \"dob_day\": \"...\",\n"
        "    \"dob_month\": \"...\",\n"
        "    \"dob_year\": \"...\",\n"
        "    \"marital_status\": \"...\",\n"
        "    \"religion\": \"...\"\n"
        "  },\n"
        "  \"contact_information\": {\n"
        "    \"email_id\": \"...\",\n"
        "    \"country\": \"...\",\n"
        "    \"mobile_number\": \"...\",\n"
        "    \"whatsapp_number\": \"...\",\n"
        "    \"whatsapp_same_as_mobile\": true/false\n"
        "  },\n"
        "  \"residential_information\": {\n"
        "    \"pincode\": \"...\",\n"
        "    \"state\": \"...\",\n"
        "    \"city\": \"...\",\n"
        "    \"address_line\": \"...\"\n"
        "  },\n"
        "  \"professional_details\": {\n"
        "    \"education\": \"...\",\n"
        "    \"profession\": \"...\",\n"
        "    \"primary_profession\": \"...\",\n"
        "    \"mother_tongue\": \"...\",\n"
        "    \"info_source_tejgyan\": \"...\"\n"
        "  }\n"
        "}"
    )
    
    # Get JSON Schema for ExtractedRegistrationData
    schema = ExtractedRegistrationData.model_json_schema()
    
    # 3. Query Ollama AsyncClient
    client = AsyncClient(host=host)
    
    try:
        response = await client.chat(
            model=model_name,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64_str]
                }
            ],
            options={"temperature": 0.0, "num_ctx": config.OLLAMA_NUM_CTX, "num_predict": 1024},  # Deterministic, context size and token limit
            format="json"  # Ensure valid JSON output without strict schema constraints
        )
        
        content = response.message.content
        logger.debug(f"Ollama raw response: {content}")
        
        cleaned_content = clean_json_string(content)
        data_dict = json.loads(cleaned_content)
        
        # 4. Validate and construct Pydantic model
        extracted_data = ExtractedRegistrationData.model_validate(data_dict)
        return extracted_data
        
    except json.JSONDecodeError as jde:
        logger.error(f"Failed to decode JSON from Ollama response: {jde}")
        raise ValueError(f"Ollama returned invalid JSON: {jde}")
    except Exception as e:
        logger.error(f"Error during Ollama vision extraction for {file_path}: {e}")
        raise
