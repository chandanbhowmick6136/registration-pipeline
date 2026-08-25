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
import unidecode

logger = logging.getLogger(__name__)

# Dictionary mapping common Devanagari words and their phonetic unidecode representations to English terms
TRANSLATION_MAP = {
    # Gender
    "पुरुष": "Male",
    "स्त्री": "Female",
    "महिला": "Female",
    "purush": "Male",
    "strii": "Female",
    
    # Marital status
    "अविवाहित": "Unmarried",
    "विवाहित": "Married",
    "avivaahit": "Unmarried",
    "vivaahit": "Married",
    
    # Religion
    "हिंदू": "Hindu",
    "हिंदु": "Hindu",
    "hinduu": "Hindu",
    "hindu": "Hindu",
    "मुस्लिम": "Muslim",
    "इस्लाम": "Muslim",
    
    # Mother Tongue
    "मराठी": "Marathi",
    "हिंदी": "Hindi",
    "mraatthii": "Marathi",
    "hiindii": "Hindi",
    
    # Common boolean values
    "होय": "Yes",
    "नाही": "No",
    "हाँ": "Yes",
    "ना": "No",
    "yes": "Yes",
    "no": "No",
    
    # Profession / Job
    "गृहिणी": "Housewife",
    "grihinii": "Housewife",
    "grahani": "Housewife",
    "grihini": "Housewife",
    "नौकरी": "Job",
    "nokri": "Job",
}

def post_process_data(data_dict: dict) -> dict:
    """Post-processes extracted data to translate common words and transliterate Devanagari script."""
    def process_val(val: str, field_name: str = "") -> str:
        if not val:
            return val
        val_clean = val.strip()
        
        # 1. Direct dictionary translation check (before transliteration)
        if val_clean in TRANSLATION_MAP:
            return TRANSLATION_MAP[val_clean]
            
        # 2. Check if string contains any Devanagari/non-ASCII characters
        if any(ord(c) > 127 for c in val_clean):
            # Transliterate (e.g. 'जालेनी' -> 'jaalenii')
            trans_val = unidecode.unidecode(val_clean).strip()
            
            # Capitalize names/addresses for neatness
            if field_name in ["first_name", "middle_name", "last_name", "address_line", "city", "state", "info_source_tejgyan"]:
                trans_val = " ".join(w.capitalize() for w in trans_val.split())
                
            # 3. Check transliterated value in map
            trans_lower = trans_val.lower()
            if trans_lower in TRANSLATION_MAP:
                return TRANSLATION_MAP[trans_lower]
                
            return trans_val
            
        return val_clean

    # Iterate over the nested structure and update string values
    for section_name in ["personal_details", "contact_information", "residential_information", "professional_details", "khoji_id_proofs"]:
        if section_name in data_dict and isinstance(data_dict[section_name], dict):
            sec = data_dict[section_name]
            for k, v in sec.items():
                if isinstance(v, str):
                    sec[k] = process_val(v, k)
                    
    return data_dict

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
    """Resizes an image (keeping aspect ratio) so its max dimension is max_dim, returning JPEG bytes."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.thumbnail((max_dim, max_dim))
        
        # Convert transparent modes to RGB with white background before saving to JPEG
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            background = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            background.paste(img, mask=img.split()[3])
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")
            
        out_buf = io.BytesIO()
        img.save(out_buf, format="JPEG", quality=85)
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
    return resize_image_bytes(img_bytes, max_dim=2048)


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
        "The attached image is a scanned registration form handwritten in Hindi/Marathi/English.\n"
        "Your task is to read the handwritten values in the image, translate them into English, and output them in JSON.\n\n"
        "RULES FOR EXTRACTION:\n"
        "1. Extract all personal names (First Name, Middle Name, Surname) and address fields from the form. "
        "Transliterate Devanagari script phonetically into English characters (e.g. 'नालिनी' -> 'Nalini', 'प्रकाश' -> 'Prakash', 'इतोरे' -> 'Itore', 'भुसावल' -> 'Bhusawal').\n"
        "2. Parse the birth date ('जन्म तारीख') from the form. Split it into dob_day, dob_month, and dob_year. "
        "For example, if the birth date is '13/07/1959', then dob_day='13', dob_month='07', dob_year='1959'. Do not confuse the birth date with the age ('उम्र') field.\n"
        "3. Translate Hindi/Marathi common terms to English. For example:\n"
        "   - Gender: 'स्त्री' or 'महिला' -> 'Female', 'पुरुष' -> 'Male'.\n"
        "   - Marital Status: 'विवाहिका' or 'विवाहित' -> 'Married', 'अविवाहित' -> 'Unmarried'.\n"
        "   - Profession: 'गृहिणी' -> 'Housewife', 'नौकरी' -> 'Job'.\n"
        "4. If a field is empty, blank, or has a line drawn through it, set its value to null or an empty string.\n"
        "5. Output ONLY the raw JSON conforming strictly to this structure:\n"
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
    
    # 3. Query Cloud Gemini or Local Ollama
    if model_name.startswith("gemini"):
        api_key = config.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is not configured. Please set the GEMINI_API_KEY environment variable in your compose or host system."
            )
            
        from google import genai
        from google.genai import types
        
        client = genai.Client(api_key=api_key)
        
        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                    prompt
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ExtractedRegistrationData,
                    temperature=0.0
                )
            )
            content = response.text
            logger.debug(f"Gemini raw response: {content}")
            
            cleaned_content = clean_json_string(content)
            data_dict = json.loads(cleaned_content)
            
            # Post-process data to translate and transliterate any leaked Devanagari script
            data_dict = post_process_data(data_dict)
            
            # Validate and construct Pydantic model
            extracted_data = ExtractedRegistrationData.model_validate(data_dict)
            return extracted_data
            
        except json.JSONDecodeError as jde:
            logger.error(f"Failed to decode JSON from Gemini response: {jde}")
            raise ValueError(f"Gemini returned invalid JSON: {jde}")
        except Exception as e:
            logger.error(f"Error during Gemini vision extraction for {file_path}: {e}")
            raise

    # Query Ollama AsyncClient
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
        
        # Post-process data to translate and transliterate any leaked Devanagari script
        data_dict = post_process_data(data_dict)
        
        # 4. Validate and construct Pydantic model
        extracted_data = ExtractedRegistrationData.model_validate(data_dict)
        return extracted_data
        
    except json.JSONDecodeError as jde:
        logger.error(f"Failed to decode JSON from Ollama response: {jde}")
        raise ValueError(f"Ollama returned invalid JSON: {jde}")
    except Exception as e:
        logger.error(f"Error during Ollama vision extraction for {file_path}: {e}")
        raise
