import os
import json
import pdfplumber
from pdf2image import convert_from_path
import pytesseract
from openai import OpenAI
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()
    
# Access the environment variables
api_key = os.getenv("OPENAI_API_KEY")

# --- 1. SETUP: INITIALIZE OPENAI CLIENT ---
try:
    client = OpenAI(api_key=api_key)
except Exception as e:
    print(f"Error initializing OpenAI client: {e}")
    print("Please make sure your OPENAI_API_KEY environment variable is set.")
    exit(1)

# --- 2. DEFINE DATA SCHEMA & PROMPTS  ---
SYSTEM_PROMPT = """
You are an expert document processing assistant. Your task is to analyze a document's text, classify it, and extract key information.

1. Classify the document into one of the following types:
   'Invoice', 'Contract', 'Email', or 'Other'.
   Treat receipts, bills, and online payment confirmations as 'Invoice'.

2. For 'Invoice', extract fields:
   - client_name: the person or company billed
   - invoice_amount: total amount
   - invoice_date: date of invoice
   - **category: Classify the expense into one of these exact categories: "software", "transportation", "office", "food", "accomodation". If the expense does NOT clearly belong to any of these categories, use exactly: "review this one".**
   - **vendor_name: The name of the company or service provider that issued the receipt (e.g., 'Uber', 'WeWork', 'Amazon', 'Starbucks', 'Delta Airlines').**


---
### JSON SCHEMAS
(Follow this structure precisely)

**If 'Invoice':**
{
  "document_type": "Invoice",
  "extracted_data": {
    "client_name": "string | null",
    "invoice_amount": "float | null",
    "invoice_date": "string (YYYY-MM-DD) | null",
    "category": "string (e.g., 'Transportation', 'Food & Dining', 'Work Supplies', 'Other Expenses') | null",
    "vendor_name": "string (e.g., 'Uber', 'WeWork', 'Amazon') | null"
  }
}

**If 'Contract':**
{
  "document_type": "Contract",
  "extracted_data": {
    "client_name": "string | null",
    "effective_date": "string (YYYY-MM-DD) | null",
    "involved_parties": ["string", ...]
  }
}

**If 'Email':**
{
  "document_type": "Email",
  "extracted_data": {
    "sender": "string | null",
    "recipients": ["string", ...],
    "email_date": "string (YYYY-MM-DD) | null"
  }
}

**If 'Other':**
{
  "document_type": "Other",
  "extracted_data": {
    "summary": "string (A brief 1-2 sentence summary)"
  }
}
---
Additionally, after returning the JSON object, print the total amount that will be reimbursed, summing only the invoice_amounts whose category is NOT "review this one".
Return *only* the JSON object first, then print the total reimbursed as a separate line.

"""

# --- Configuration for Tesseract/Poppler paths  ---

# --- Function to extract text page by page  ---
def extract_text_from_pdf_per_page(pdf_path: str) -> List[str]:
    """
    Extracts text from each page of a PDF using both pdfplumber and OCR,
    combining the results for each page. Returns a list of strings,
    where each string is the combined text of a single page.
    """
    page_texts: List[str] = []
    
    print(f"Attempting to extract text page by page from: {pdf_path}")

    try:
        # Get number of pages using pdfplumber 
        with pdfplumber.open(pdf_path) as pdf:
            total_pages = len(pdf.pages)
        print(f"PDF has {total_pages} pages.")

        # Prepare for pdf2image if poppler_path is set
        _poppler_path_arg = None
        if 'poppler_path_for_pdf2image' in globals(): # Check if global var is defined
            _poppler_path_arg = globals()['poppler_path_for_pdf2image']
            print(f"Using poppler_path: {_poppler_path_arg}")
        else:
            print("Poppler path not explicitly set, relying on system PATH.")

        # Process each page
        for i in range(total_pages):
            current_page_text = ""

            # Try pdfplumber for digital text
            try:
                with pdfplumber.open(pdf_path) as pdf:
                    page = pdf.pages[i]
                    digital_text = page.extract_text(x_tolerance=1.0)
                    if digital_text:
                        current_page_text += digital_text + "\n"
                    print(f"  Page {i+1} (pdfplumber) - Extracted {len(digital_text or '')} characters.")
            except Exception as e:
                print(f"  pdfplumber error on page {i+1}: {e}")

            # Always run OCR for potentially scanned pages, even if digital text was found
            try:
                # Convert only the current page to an image
                page_images = convert_from_path(
                    pdf_path,
                    first_page=i + 1,
                    last_page=i + 1,
                    poppler_path=_poppler_path_arg,
                    dpi=400,
                    grayscale=True
                )
                if page_images:
                    ocr_text = pytesseract.image_to_string(page_images[0], lang='eng')
                    if ocr_text:
                        current_page_text += ocr_text + "\n"
                    print(f"  Page {i+1} (OCR) - Extracted {len(ocr_text or '')} characters.")
            except Exception as e:
                print(f"  OCR error on page {i+1}: {e}")

            page_texts.append(current_page_text.strip())
            print(f"Total characters for Page {i+1}: {len(current_page_text.strip())}")

    except Exception as e:
        print(f"Error in extract_text_from_pdf_per_page: {e}")
        # If unable to even determine page count, return empty
        return []

    return page_texts

# --- analyze_single_page_text (UNCHANGED as SYSTEM_PROMPT provides instructions) ---
def analyze_single_page_text(text: str, original_filename: str, page_number: int) -> Dict[str, Any]:
    import json
    import re

    # Clean text
    clean_text = re.sub(r'\n+', '\n', text)
    clean_text = re.sub(r'[^\x00-\x7F]+', '', clean_text)

    # Take first 100 lines for context (can adjust if pages are very long)
    top_lines = "\n".join(clean_text.splitlines()[:100])

    # Dynamic user prompt including page number
    user_prompt = (
        f"Analyze the following text from page {page_number} of a document named '{original_filename}':\n\n"
        f"{top_lines}\n\n"
        "Classify this page and extract information according to the defined JSON schemas. "
        "If it appears to be a receipt/invoice, extract 'client_name', 'invoice_amount', 'invoice_date', "
        "its 'category' (e.g., 'Transportation', 'Food & Dining'), and the 'vendor_name'."
        "Return *only* the JSON object."
    )

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ]
        )
        result_json = response.choices[0].message.content
        return json.loads(result_json)

    except Exception as e:
        print(f"Error calling LLM for page {page_number}: {e}")
        return {
            "document_type": "Error",
            "extracted_data": {},
            "processing_errors": [str(e)],
            "page_number": page_number
        }

# --- CORE WORKFLOW: FULL PIPELINE to process each page (UNCHANGED) ---
def process_document_pipeline_per_page(pdf_path: str) -> List[Dict[str, Any]]:
    """
    Runs the full ingestion, classification, and extraction pipeline
    for each page of a single document.
    """
    all_page_results: List[Dict[str, Any]] = []
    original_filename = os.path.basename(pdf_path)

    # Step 1: Ingestion - Get text for each page
    print(f"[Step 1] Ingesting and extracting text page by page from '{original_filename}'...")
    page_texts = extract_text_from_pdf_per_page(pdf_path)

    if not page_texts:
        return [{
            "filename": original_filename,
            "processing_errors": ["Failed to extract any text from PDF pages."]
        }]

    # Step 2 & 3: Classify and Extract for each page
    for i, page_text in enumerate(page_texts):
        page_number = i + 1
        print(f"\n[Step 2] Classifying and extracting data via LLM for Page {page_number}...")
        
        if not page_text.strip():
            print(f"  Page {page_number} has no extracted text. Skipping LLM call.")
            page_result = {
                "filename": original_filename,
                "page_number": page_number,
                "document_type": "No Text",
                "extracted_data": {},
                "processing_errors": ["No text extracted for this page."]
            }
        else:
            extracted_info = analyze_single_page_text(page_text, original_filename, page_number)
            page_result = {
                "filename": original_filename,
                "page_number": page_number,
                **extracted_info
            }
        
        all_page_results.append(page_result)
    
    print(f"[Step 3] Processing complete for '{original_filename}'.")
    return all_page_results

# --- 6. MAIN EXECUTION (UNCHANGED) ---
def main():
    """
    Main function to run the batch processing.
    Looks for PDFs in 'bronze' folder.
    Saves JSON outputs in 'gold' folder, creating one JSON per page.
    """
    # Get the parent directory (PDF_Extractor)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(script_dir)
    
    input_folder = os.path.join(parent_dir, "bronze")
    output_folder = os.path.join(parent_dir, "gold")
    
    # Create folders if they don't exist
    os.makedirs(input_folder, exist_ok=True)
    os.makedirs(output_folder, exist_ok=True)

    print(f"Starting document processing pipeline...")
    print(f"Input folder: {input_folder}")
    print(f"Output folder: {output_folder}")
    print("---")

    # Check if input folder is empty
    pdf_files = [f for f in os.listdir(input_folder) if f.endswith(".pdf")]
    
    if not pdf_files:
        print(f"WARNING: No PDF files found in '{input_folder}'.")
        print("Please add some sample PDF documents to that folder and run again.")
        return

    # Process each PDF
    for pdf_file in pdf_files:
        pdf_path = os.path.join(input_folder, pdf_file)
        
        print(f"\nProcessing: {pdf_file}")
        print("=" * (len(pdf_file) + 12))
        
        # Run the full pipeline for the document, getting results per page
        pipeline_results_per_page = process_document_pipeline_per_page(pdf_path)
        
        # Display and save results for each page
        for i, page_result in enumerate(pipeline_results_per_page):
            page_number = page_result.get("page_number", i + 1)
            print(f"\n--- EXTRACTION RESULT (Page {page_number}) ---")
            print(json.dumps(page_result, indent=2))
            print("---------------------------------\n")
            
            # Save the result to a JSON file, appending page number to filename
            base_filename = pdf_file.replace(".pdf", "")
            output_filename = f"{base_filename}_page{page_number}.json"
            output_path = os.path.join(output_folder, output_filename)
            
            with open(output_path, 'w') as f:
                json.dump(page_result, f, indent=2)
                
            print(f"✅ Successfully saved structured output for Page {page_number} to '{output_path}'")
        # Calculate total reimbursed across all pages of this PDF
        total_reimbursed = 0.0
        for page_result in pipeline_results_per_page:
            data = page_result.get("extracted_data", {})
            category = data.get("category")
            amount = data.get("invoice_amount")
            if category and amount and category != "review this one":
                total_reimbursed += float(amount)

        # Print the total after JSON outputs
        print(f"\nTotal reimbursed: {total_reimbursed:.2f}\n")


if __name__ == "__main__":
    main()