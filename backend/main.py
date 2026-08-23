import os
import asyncio
import argparse
import logging
import time
from datetime import datetime
from typing import List

import config
import extractor
import validator
import exporter
from models import ProcessedRecord

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("pipeline")

def gather_files(input_path: str) -> List[str]:
    """Finds all supported images and PDFs in the input path (file or directory)."""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input path '{input_path}' does not exist.")

    if os.path.isfile(input_path):
        ext = os.path.splitext(input_path.lower())[1]
        if ext in config.SUPPORTED_EXTENSIONS:
            return [input_path]
        else:
            raise ValueError(f"File format '{ext}' is not supported. Supported: {config.SUPPORTED_EXTENSIONS}")

    elif os.path.isdir(input_path):
        files_found = []
        for root, _, files in os.walk(input_path):
            for file in files:
                ext = os.path.splitext(file.lower())[1]
                if ext in config.SUPPORTED_EXTENSIONS:
                    files_found.append(os.path.join(root, file))
        return sorted(files_found)
    
    raise ValueError(f"Input path '{input_path}' is neither a file nor a directory.")

async def process_single_file(file_path: str, sem: asyncio.Semaphore, model: str) -> ProcessedRecord:
    """Acquires a semaphore token, extracts registration data, validates the address, and flags results."""
    processed_at = datetime.now().isoformat()
    filename = os.path.basename(file_path)
    
    async with sem:
        logger.info(f"Processing started: {filename}")
        start_time = time.time()
        
        record = ProcessedRecord(
            file_path=file_path,
            extraction_success=False,
            processed_at=processed_at
        )
        
        try:
            # Stage 1: Extraction & Translation
            extracted_data = await extractor.extract_registration_data(file_path, model_name=model)
            record.data = extracted_data
            record.extraction_success = True
            
            # Stage 2: Address Validation
            res_info = extracted_data.residential_information
            pincode = res_info.pincode
            city = res_info.city
            state = res_info.state
            
            validation_res = await validator.validate_address(pincode, city, state)
            record.address_validation = validation_res
            
        except Exception as e:
            logger.error(f"Error processing {filename}: {e}")
            record.extraction_success = False
            record.flagged_reasons = [f"Extraction Error: {str(e)}"]
            
        # Stage 3: Flagging evaluation
        exporter.evaluate_and_flag_record(record)
        
        duration = time.time() - start_time
        status = "SUCCESS" if record.extraction_success else "FAILED"
        addr_valid = record.address_validation.is_address_valid if record.address_validation else False
        logger.info(
            f"Finished: {filename} | Status: {status} | "
            f"Address Valid: {addr_valid} | "
            f"Flagged for Review: {record.flagged_for_manual_review} | "
            f"Time: {duration:.2f}s"
        )
        return record

async def async_main(args: argparse.Namespace) -> None:
    """Async coordinator of the batch pipeline."""
    # 1. Gather all files
    try:
        files = gather_files(args.input)
    except Exception as e:
        logger.error(str(e))
        return
        
    total_files = len(files)
    if total_files == 0:
        logger.warning(f"No supported images or PDFs found in input path '{args.input}'")
        return
        
    logger.info(f"Gathered {total_files} files for processing (concurrency level: {args.concurrency})...")
    
    # 2. Process files in batch with concurrency limit
    sem = asyncio.Semaphore(args.concurrency)
    tasks = [process_single_file(f, sem, args.model) for f in files]
    
    start_batch_time = time.time()
    records = await asyncio.gather(*tasks)
    total_duration = time.time() - start_batch_time
    
    # 3. Compile Statistics
    successful_ocr = sum(1 for r in records if r.extraction_success)
    valid_addresses = sum(1 for r in records if r.address_validation and r.address_validation.is_address_valid)
    flagged_records = sum(1 for r in records if r.flagged_for_manual_review)
    
    logger.info("================ Pipeline Execution Summary ================")
    logger.info(f"Total files processed:  {total_files}")
    logger.info(f"Successful extractions: {successful_ocr} / {total_files}")
    logger.info(f"Valid postal addresses: {valid_addresses} / {total_files}")
    logger.info(f"Flagged for review:     {flagged_records} / {total_files}")
    logger.info(f"Total time elapsed:     {total_duration:.2f}s ({total_duration/total_files:.2f}s per file avg)")
    logger.info("============================================================")
    
    # 4. Determine final output destination path
    output_path = args.output
    if not output_path:
        output_path = f"output.{args.format}"
    elif os.path.isdir(output_path):
        output_path = os.path.join(output_path, f"output.{args.format}")
        
    # 5. Export results
    exporter.export_records(records, args.format, output_path)

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Production-grade pipeline to parse handwritten registration forms using Ollama and validate addresses."
    )
    parser.add_argument(
        "-i", "--input",
        required=True,
        help="Path to a single image/PDF registration form, or a directory of forms."
    )
    parser.add_argument(
        "-f", "--format",
        choices=["json", "csv"],
        default="json",
        help="Output serialization format (default: json)."
    )
    parser.add_argument(
        "-o", "--output",
        help="Destination path for the exported JSON/CSV file. If directory, output file will be created inside."
    )
    parser.add_argument(
        "-c", "--concurrency",
        type=int,
        default=config.DEFAULT_CONCURRENCY,
        help=f"Number of parallel async workers for processing (default: {config.DEFAULT_CONCURRENCY})."
    )
    parser.add_argument(
        "-m", "--model",
        default=config.OLLAMA_MODEL,
        help=f"Ollama vision model to query (default: {config.OLLAMA_MODEL})."
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable detailed DEBUG level logs."
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        
    asyncio.run(async_main(args))

if __name__ == "__main__":
    main()
