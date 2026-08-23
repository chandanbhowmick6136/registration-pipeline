from pydantic import BaseModel, Field
from typing import Optional, List

class PersonalDetails(BaseModel):
    first_name: Optional[str] = Field(None, description="Extracted and English-transliterated first name of the registrant")
    middle_name: Optional[str] = Field(None, description="Extracted and English-transliterated middle name of the registrant")
    last_name: Optional[str] = Field(None, description="Extracted and English-transliterated last name of the registrant")
    gender: Optional[str] = Field(None, description="Gender of the registrant (e.g., Male, Female)")
    dob_day: Optional[str] = Field(None, description="Day part of Date of Birth (DD)")
    dob_month: Optional[str] = Field(None, description="Month part of Date of Birth (MM or name)")
    dob_year: Optional[str] = Field(None, description="Year part of Date of Birth (YYYY)")
    marital_status: Optional[str] = Field(None, description="Marital status of the registrant")
    religion: Optional[str] = Field(None, description="Religion of the registrant")

class ContactInformation(BaseModel):
    email_id: Optional[str] = Field(None, description="Email ID")
    country: Optional[str] = Field(None, description="Country name")
    mobile_number: Optional[str] = Field(None, description="Mobile number")
    whatsapp_number: Optional[str] = Field(None, description="WhatsApp number if different or provided")
    whatsapp_same_as_mobile: Optional[bool] = Field(None, description="True if WhatsApp number is same as mobile number")

class ResidentialInformation(BaseModel):
    pincode: Optional[str] = Field(None, description="6-digit postal pincode")
    state: Optional[str] = Field(None, description="Extracted state (e.g. Maharashtra, Hindi-speaking states, etc.)")
    city: Optional[str] = Field(None, description="Extracted city, town, or village name")
    address_line: Optional[str] = Field(None, description="Full residential address details excluding pincode, city, state")

class KhojiIDProofs(BaseModel):
    tejsthan: Optional[str] = Field(None, description="Tejsthan details if mentioned")
    pan_number: Optional[str] = Field(None, description="Permanent Account Number (PAN)")
    aadhar_number: Optional[str] = Field(None, description="Aadhar number")
    passport_number: Optional[str] = Field(None, description="Passport number")
    driving_licence_number: Optional[str] = Field(None, description="Driving licence number")

class ProfessionalDetails(BaseModel):
    education: Optional[str] = Field(None, description="Education details / degree")
    profession: Optional[str] = Field(None, description="Current profession")
    primary_profession: Optional[str] = Field(None, description="Primary/major area of profession")
    mother_tongue: Optional[str] = Field(None, description="Mother tongue of the registrant")
    info_source_tejgyan: Optional[str] = Field(None, description="Source of information about Tej Gyan / how they heard about it")

class ExtractedRegistrationData(BaseModel):
    personal_details: PersonalDetails = Field(default_factory=PersonalDetails)
    contact_information: ContactInformation = Field(default_factory=ContactInformation)
    residential_information: ResidentialInformation = Field(default_factory=ResidentialInformation)
    khoji_id_proofs: KhojiIDProofs = Field(default_factory=KhojiIDProofs)
    professional_details: ProfessionalDetails = Field(default_factory=ProfessionalDetails)

class AddressValidationResult(BaseModel):
    is_address_valid: bool = Field(False, description="Whether the pincode exists and city/state are valid match")
    validation_error_message: Optional[str] = Field(None, description="Reason for validation failure if any")
    address_match_confidence: float = Field(0.0, description="Match score of city/state against postal API records (0.0 to 1.0)")

class ProcessedRecord(BaseModel):
    file_path: str = Field(..., description="Local path of the processed document")
    extraction_success: bool = Field(False, description="True if LLM successfully extracted structure")
    data: Optional[ExtractedRegistrationData] = Field(None, description="The successfully extracted structured data")
    address_validation: Optional[AddressValidationResult] = Field(None, description="Postal address validation and comparison result")
    flagged_for_manual_review: bool = Field(False, description="True if any extraction, structure, or validation error warrants manual review")
    flagged_reasons: List[str] = Field(default_factory=list, description="List of reasons for manual review flagging")
    processed_at: str = Field(..., description="Timestamp of when this file was processed")
