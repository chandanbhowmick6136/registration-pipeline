import json
import csv
import logging
from typing import List
import os

import config
from models import ProcessedRecord

logger = logging.getLogger(__name__)

def evaluate_and_flag_record(record: ProcessedRecord) -> ProcessedRecord:
    """
    Evaluates extraction results and address validation to determine if
    the record should be flagged for manual review, updating the record in place.
    """
    reasons = []
    
    # 1. Check extraction status
    if not record.extraction_success:
        reasons.append("Vision OCR extraction failed or Ollama response was malformed")
        record.flagged_for_manual_review = True
        record.flagged_reasons = reasons
        return record
        
    if not record.data:
        reasons.append("Extracted data block is empty")
        record.flagged_for_manual_review = True
        record.flagged_reasons = reasons
        return record

    data = record.data

    # 2. Check crucial missing fields
    personal = data.personal_details
    contact = data.contact_information
    residential = data.residential_information

    if not personal.first_name:
        reasons.append("Crucial field missing: First name")
        
    # Check contact fields
    has_mobile = bool(contact.mobile_number and "".join(filter(str.isdigit, contact.mobile_number)))
    has_whatsapp = bool(contact.whatsapp_number and "".join(filter(str.isdigit, contact.whatsapp_number)))
    if not has_mobile and not has_whatsapp:
        reasons.append("Crucial field missing: Both Mobile and WhatsApp numbers are absent")

    # 3. Check address validation
    if not record.address_validation:
        reasons.append("Address verification did not run")
    else:
        addr = record.address_validation
        if not addr.is_address_valid:
            reasons.append(f"Address validation failed: {addr.validation_error_message or 'Unknown error'}")
        elif addr.address_match_confidence < config.FUZZY_MATCH_THRESHOLD:
            reasons.append(f"Low address match confidence ({addr.address_match_confidence:.2f} < {config.FUZZY_MATCH_THRESHOLD:.2f})")

    # 4. Check for invalid data format anomalies
    if residential.pincode:
        clean_pin = "".join(filter(str.isdigit, residential.pincode))
        if len(clean_pin) != 6:
            reasons.append(f"Format error: Extracted Pincode '{residential.pincode}' is not 6 digits")

    if has_mobile:
        clean_mob = "".join(filter(str.isdigit, contact.mobile_number))
        if len(clean_mob) < 10:
            reasons.append(f"Format error: Mobile number '{contact.mobile_number}' is less than 10 digits")

    if reasons:
        record.flagged_for_manual_review = True
        record.flagged_reasons = reasons
    else:
        record.flagged_for_manual_review = False
        record.flagged_reasons = []

    return record

def flatten_record(record: ProcessedRecord) -> dict:
    """Flattens a ProcessedRecord into a dictionary suitable for writing CSV headers."""
    # Base metadata
    row = {
        "file_path": record.file_path,
        "processed_at": record.processed_at,
        "extraction_success": str(record.extraction_success),
        "flagged_for_manual_review": str(record.flagged_for_manual_review),
        "flagged_reasons": "; ".join(record.flagged_reasons),
    }

    # Group fields for loop extraction
    personal_fields = ["first_name", "middle_name", "last_name", "gender", "dob_day", "dob_month", "dob_year", "marital_status", "religion"]
    contact_fields = ["email_id", "country", "mobile_number", "whatsapp_number", "whatsapp_same_as_mobile"]
    residential_fields = ["pincode", "state", "city", "address_line"]
    id_fields = ["tejsthan", "pan_number", "aadhar_number", "passport_number", "driving_licence_number"]
    prof_fields = ["education", "profession", "primary_profession", "mother_tongue", "info_source_tejgyan"]

    # Map details if extraction was successful
    for f in personal_fields:
        row[f"personal_{f}"] = getattr(record.data.personal_details, f, None) if record.data else None
    for f in contact_fields:
        row[f"contact_{f}"] = getattr(record.data.contact_information, f, None) if record.data else None
    for f in residential_fields:
        row[f"residential_{f}"] = getattr(record.data.residential_information, f, None) if record.data else None
    for f in id_fields:
        row[f"id_{f}"] = getattr(record.data.khoji_id_proofs, f, None) if record.data else None
    for f in prof_fields:
        row[f"prof_{f}"] = getattr(record.data.professional_details, f, None) if record.data else None

    # Map address validation result
    if record.address_validation:
        row["addr_is_valid"] = str(record.address_validation.is_address_valid)
        row["addr_error_message"] = record.address_validation.validation_error_message or ""
        row["addr_match_confidence"] = str(record.address_validation.address_match_confidence)
    else:
        row["addr_is_valid"] = "False"
        row["addr_error_message"] = "Validation did not run"
        row["addr_match_confidence"] = "0.0"

    return row

def export_records(records: List[ProcessedRecord], output_format: str, output_path: str) -> None:
    """Exports processed records to the target path in JSON or CSV format."""
    output_format = output_format.lower()
    
    # Ensure directory exists
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)

    if output_format == "json":
        # Serialize list of Pydantic models to JSON
        data_to_dump = [r.model_dump() for r in records]
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data_to_dump, f, indent=4, ensure_ascii=False)
        logger.info(f"Successfully exported {len(records)} records to JSON at '{output_path}'")

    elif output_format == "csv":
        if not records:
            logger.warning("No records to export to CSV.")
            return

        # Flatten records to dictionary rows
        flat_rows = [flatten_record(r) for r in records]
        
        # Get headers from keys of the first row
        headers = list(flat_rows[0].keys())

        with open(output_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(flat_rows)
        logger.info(f"Successfully exported {len(records)} records to CSV at '{output_path}'")

    else:
        raise ValueError(f"Unsupported output format: {output_format}")
