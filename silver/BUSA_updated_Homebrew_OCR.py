import os
import json
import pdfplumber
from pdf2image import convert_from_path  # <-- ADDED
import pytesseract                     # <-- ADDED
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

# --- 2. DEFINE DATA SCHEMA & PROMPTS ---
# (This section is unchanged)
SYSTEM_PROMPT = """
You are an expert document processing assistant. Your task is to analyze a document's text, classify it, and extract key information.

1. Classify the document into one of the following types:
   'Invoice', 'Contract', 'Email', or 'Other'.
   Treat receipts, bills, and online payment confirmations as 'Invoice'.

2. For 'Invoice', extract fields:
   - client_name: the person or company billed
   - invoice_amount: total amount
   - invoice_date: date of invoice


---
### JSON SCHEMAS
(Follow this structure precisely)

**If 'Invoice':**
{
  "document_type": "Invoice",
  "extracted_data": {
    "client_name": "string | null",
    "invoice_amount": "float | null",
    "invoice_date": "string (YYYY-MM-DD) | null"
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

Return *only* the JSON object.
"""

# --- 3. PIPELINE STEP: INGESTION (MODIFIED WITH OCR) ---
# <-- THIS ENTIRE FUNCTION IS REPLACED -->
from pdfplumber import open as pdf_open
from pdf2image import convert_from_path
import pytesseract
import os

# --- ADD THESE LINES IF TESSERACT/POPPLER ARE NOT IN YOUR SYSTEM PATH ---
# Example for Windows:
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# poppler_path = r'C:\Program Files\poppler-23.08.0\bin' # Adjust version and path as needed
# ------------------------------------------------------------------------

from pdfplumber import open as pdf_open
from pdf2image import convert_from_path
import pytesseract
import os

# --- ADD THESE LINES IF TESSERACT/POPPLER ARE NOT IN YOUR SYSTEM PATH ---
# Example for Windows:
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# poppler_path = r'C:\Program Files\poppler-23.08.0\bin' # Adjust version and path as needed
# ------------------------------------------------------------------------

from pdfplumber import open as pdf_open
from pdf2image import convert_from_path
import pytesseract
import os

# --- ADD THESE LINES IF TESSERACT/POPPLER ARE NOT IN YOUR SYSTEM PATH ---
# Example for Windows:
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# poppler_path = r'C:\Program Files\poppler-23.08.0\bin' # Adjust version and path as needed
# ------------------------------------------------------------------------

def extract_text_from_pdf(pdf_path: str) -> str:
    """
    Extracts text from a PDF.
    1. Try pdfplumber for digital text PDFs.
    2. ALWAYS fall back to OCR to ensure comprehensive extraction.
    """
    text_from_pdfplumber = ""
    print(f"Attempting to extract text from: {pdf_path}")

    # Step 1: pdfplumber
    print("Trying pdfplumber for digital text...")
    try:
        with pdf_open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            print(f"PDF has {page_count} pages.")
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text(x_tolerance=1.0)
                if page_text:
                    text_from_pdfplumber += page_text + "\n"
                print(f"  Page {i+1} (pdfplumber) - Extracted {len(page_text or '')} characters.")
        
        if text_from_pdfplumber.strip():
            print(f"pdfplumber extracted {len(text_from_pdfplumber.strip())} characters.")
        else:
            print("pdfplumber extracted no significant digital text.")

    except Exception as e:
        print(f"pdfplumber encountered an error: {e}")
        text_from_pdfplumber = "" # Reset text if pdfplumber failed completely

    # Step 2: OCR (always run for comprehensive extraction)
    text_from_ocr = ""
    print("Applying OCR with pytesseract for potentially scanned pages...")
    try:
        # Check if poppler_path is defined in the local scope, if not, rely on PATH
        _poppler_path_arg = locals().get('poppler_path')
        if _poppler_path_arg:
            print(f"Using poppler_path: {_poppler_path_arg}")
            pages = convert_from_path(pdf_path, poppler_path=_poppler_path_arg, dpi=400, grayscale=True)
        else:
            print("Poppler path not explicitly set, relying on system PATH.")
            pages = convert_from_path(pdf_path, dpi=400, grayscale=True)

        for i, page in enumerate(pages):
            page_text = pytesseract.image_to_string(page, lang='eng')
            if page_text:
                text_from_ocr += page_text + "\n"
            print(f"  Page {i+1} (OCR) - Extracted {len(page_text or '')} characters.")

    except Exception as e:
        print(f"OCR (pytesseract/pdf2image) encountered an error: {e}")
        # import traceback
        # traceback.print_exc()

    # Combine results, prioritizing digital text but ensuring OCR is included
    # A simple concatenation might duplicate text if pdfplumber and OCR both found it.
    # For now, let's just concatenate and let the LLM handle redundancy.
    combined_text = text_from_pdfplumber + "\n" + text_from_ocr
    
    final_text_length = len(combined_text.strip())
    print(f"Total characters extracted after all attempts (pdfplumber + OCR): {final_text_length}")
    if final_text_length < 50:
        print("WARNING: Insufficient text extracted. Document may still be unreadable by LLM.")
    return combined_text


# --- 4. PIPELINE STEPS: CLASSIFICATION & EXTRACTION ---
# (This section is unchanged)
def analyze_document_text(text: str) -> Dict[str, Any]:
    import json
    import re

    # Clean text
    clean_text = re.sub(r'\n+', '\n', text)
    clean_text = re.sub(r'[^\x00-\x7F]+', '', clean_text)

    # Take first 100 lines for context
    top_lines = "\n".join(clean_text.splitlines()[:100])

    user_prompt = (
        f"Here is a receipt document text:\n{top_lines}\n\n"
        "Please provide a brief 1-2 sentence summary of the receipt. "
        "Return only a JSON object according to this schema:\n"
        "{\n"
        "  \"document_type\": \"Other\",\n"
        "  \"extracted_data\": {\n"
        "    \"summary\": \"string\"\n"
        "  }\n"
        "}"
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
        print(f"Error calling LLM: {e}")
        return {
            "document_type": "Error",
            "extracted_data": {},
            "processing_errors": [str(e)]
        }


# --- 5. CORE WORKFLOW: FULL PIPELINE ---
# (This section is unchanged)
def process_document_pipeline(pdf_path: str) -> Dict[str, Any]:
    """
    Runs the full ingestion, classification, and extraction pipeline
    for a single document.
    """
    # Step 1: Ingestion
    print(f"[Step 1] Ingesting and extracting text from '{pdf_path}'...")
    text = extract_text_from_pdf(pdf_path)

    if not text:
        return {
            "filename": os.path.basename(pdf_path),
            "processing_errors": ["Failed to extract text from PDF."]
        }

    # Step 2 & 3: Classification and Extraction
    print("[Step 2] Classifying and extracting data via LLM...")
    extracted_info = analyze_document_text(text)
    
    # Step 4: Final Structuring
    # Combine filename with the LLM output
    final_output = {
        "filename": os.path.basename(pdf_path),
        **extracted_info
    }
    
    print("[Step 3] Processing complete.")
    return final_output

# --- 6. MAIN EXECUTION ---
# (This section is unchanged)
def main():
    """
    Main function to run the batch processing.
    Looks for PDFs in 'documents_to_process' folder.
    Saves JSON outputs in 'processed_outputs' folder.
    """
    input_folder = "bronze"
    output_folder = "gold"
    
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
        
        # Run the full pipeline for the document
        pipeline_result = process_document_pipeline(pdf_path)
        
        # Display the result in the console
        print("\n--- EXTRACTION RESULT ---")
        print(json.dumps(pipeline_result, indent=2))
        print("-------------------------\n")
        
        # Save the result to a JSON file
        output_filename = pdf_file.replace(".pdf", ".json")
        output_path = os.path.join(output_folder, output_filename)
        
        with open(output_path, 'w')as f:
            
            json.dump(pipeline_result, f, indent=2)
            
        print(f"✅ Successfully saved structured output to '{output_path}'")

if __name__ == "__main__":
    main()