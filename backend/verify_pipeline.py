import os
import sys
import asyncio
import json

import config

# Set temporary cache path for validation tests so we don't mess up production cache
TEST_DB_PATH = os.path.join(os.path.dirname(__file__), "test_pincode_cache.db")
config.CACHE_DB_PATH = TEST_DB_PATH

import models
import validator
import exporter

# Mock API response for pincode 411019 (Akurdi, Pune)
MOCK_API_RESPONSE = [
    {
        "Message": "Number of pincode found: 2",
        "Status": "Success",
        "PostOffice": [
            {
                "Name": "Akurdi",
                "State": "Maharashtra",
                "District": "Pune",
                "Division": "Pune",
                "Region": "Pune",
                "Circle": "Maharashtra"
            },
            {
                "Name": "Chinchwad East",
                "State": "Maharashtra",
                "District": "Pune",
                "Division": "Pune",
                "Region": "Pune",
                "Circle": "Maharashtra"
            }
        ]
    }
]

async def run_tests():
    print("Starting pipeline validation tests...")
    
    # Clean up test database if it exists
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
        
    try:
        # Test 1: SQLite Cache DB Initialization
        print("Test 1: Initializing database cache...")
        validator.init_db()
        assert os.path.exists(TEST_DB_PATH), "Test DB file was not created!"
        
        # Test 2: Local Database Cache Set/Get
        print("Test 2: Testing database cache write/read...")
        validator.set_cached_response("411019", MOCK_API_RESPONSE)
        cached = validator.get_cached_response("411019")
        assert cached is not None, "Failed to retrieve cached response!"
        assert cached[0]["Status"] == "Success", "Cached data is corrupted!"
        assert len(cached[0]["PostOffice"]) == 2, "Cached details are missing!"
        
        # Test 3: Fuzzy Address Matching
        print("Test 3: Testing fuzzy matching logic...")
        # Exact match
        res_exact = await validator.validate_address("411019", "Akurdi", "Maharashtra")
        assert res_exact.is_address_valid, f"Exact match failed: {res_exact.validation_error_message}"
        assert res_exact.address_match_confidence == 1.0, f"Expected 1.0 confidence, got {res_exact.address_match_confidence}"
        
        # Close fuzzy match (case/whitespace differences)
        res_fuzzy = await validator.validate_address("411019", "  akurdi ", "maharashtra")
        assert res_fuzzy.is_address_valid, f"Fuzzy match failed: {res_fuzzy.validation_error_message}"
        assert res_fuzzy.address_match_confidence == 1.0, f"Expected 1.0 confidence, got {res_fuzzy.address_match_confidence}"
        
        # Regional check (city set to District "Pune" instead of "Akurdi")
        res_district = await validator.validate_address("411019", "Pune", "Maharashtra")
        assert res_district.is_address_valid, f"District match failed: {res_district.validation_error_message}"
        assert res_district.address_match_confidence == 1.0, f"Expected 1.0 confidence, got {res_district.address_match_confidence}"
        
        # Mismatched city
        res_mismatch = await validator.validate_address("411019", "Mumbai", "Maharashtra")
        assert not res_mismatch.is_address_valid, "Expected mismatch validation to fail!"
        assert res_mismatch.address_match_confidence < config.FUZZY_MATCH_THRESHOLD
        
        # Invalid pincode check
        res_invalid_pin = await validator.validate_address("000000", "Akurdi", "Maharashtra")
        assert not res_invalid_pin.is_address_valid, "Expected validation of nonexistent pincode to fail!"
        
        # Test 4: Record Flagging Evaluation
        print("Test 4: Testing record flagging rules...")
        # A perfect record
        record_good = models.ProcessedRecord(
            file_path="mock_form.png",
            extraction_success=True,
            processed_at="2026-08-24T00:00:00",
            data=models.ExtractedRegistrationData(
                personal_details=models.PersonalDetails(first_name="Ram", last_name="Sharma"),
                contact_information=models.ContactInformation(mobile_number="9876543210"),
                residential_information=models.ResidentialInformation(pincode="411019", city="Akurdi", state="Maharashtra")
            ),
            address_validation=res_exact
        )
        exporter.evaluate_and_flag_record(record_good)
        assert not record_good.flagged_for_manual_review, f"Good record flagged unexpectedly: {record_good.flagged_reasons}"
        
        # Incomplete record (missing names)
        record_bad_name = models.ProcessedRecord(
            file_path="mock_form.png",
            extraction_success=True,
            processed_at="2026-08-24T00:00:00",
            data=models.ExtractedRegistrationData(
                personal_details=models.PersonalDetails(last_name="Sharma"), # missing first_name
                contact_information=models.ContactInformation(mobile_number="9876543210"),
                residential_information=models.ResidentialInformation(pincode="411019", city="Akurdi", state="Maharashtra")
            ),
            address_validation=res_exact
        )
        exporter.evaluate_and_flag_record(record_bad_name)
        assert record_bad_name.flagged_for_manual_review, "Expected record missing first_name to be flagged!"
        assert "Crucial field missing: First name" in record_bad_name.flagged_reasons
        
        # Failed address validation record
        record_bad_addr = models.ProcessedRecord(
            file_path="mock_form.png",
            extraction_success=True,
            processed_at="2026-08-24T00:00:00",
            data=models.ExtractedRegistrationData(
                personal_details=models.PersonalDetails(first_name="Ram", last_name="Sharma"),
                contact_information=models.ContactInformation(mobile_number="9876543210"),
                residential_information=models.ResidentialInformation(pincode="411019", city="Mumbai", state="Maharashtra")
            ),
            address_validation=res_mismatch
        )
        exporter.evaluate_and_flag_record(record_bad_addr)
        assert record_bad_addr.flagged_for_manual_review, "Expected record with validation failures to be flagged!"
        
        # Test 5: CSV and JSON Exports
        print("Test 5: Testing export serializers...")
        temp_json = "temp_test_output.json"
        temp_csv = "temp_test_output.csv"
        
        records = [record_good, record_bad_name, record_bad_addr]
        
        # JSON
        exporter.export_records(records, "json", temp_json)
        assert os.path.exists(temp_json), "JSON export file not created!"
        with open(temp_json, "r") as f:
            data = json.load(f)
            assert len(data) == 3, "JSON exported incorrect number of records"
            
        # CSV
        exporter.export_records(records, "csv", temp_csv)
        assert os.path.exists(temp_csv), "CSV export file not created!"
        
        # Cleanup temp outputs
        for path in [temp_json, temp_csv]:
            if os.path.exists(path):
                os.remove(path)
                
        print("\nAll pipeline validation tests passed successfully! [OK]")
        
    finally:
        # Cleanup database
        if os.path.exists(TEST_DB_PATH):
            os.remove(TEST_DB_PATH)

if __name__ == "__main__":
    asyncio.run(run_tests())
