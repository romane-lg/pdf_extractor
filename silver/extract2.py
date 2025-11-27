import os
import json
import re
import pdfplumber
import pytesseract
from pdf2image import convert_from_path
from openai import OpenAI
from dotenv import load_dotenv

# --- 1. CONFIGURATION & SETUP ---
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")

try:
    client = OpenAI(api_key=api_key)
except Exception as e:
    print(f"Error initializing OpenAI: {e}")
    exit(1)

#Defining the prompt for the LLM
SYSTEM_PROMPT = """
You are an expert document processing assistant. Analyze the text, classify it, and extract info.

1. Classify as: 'Invoice', 'Contract', 'Email', or 'Other'.
   Treat receipts, bills, and payment confirmations as 'Invoice'.

2. For 'Invoice', extract:
   - client_name, invoice_amount, invoice_date, vendor_name
   - category: "software", "transportation", "office", "food", "accomodation". If none fit, use "review this one".
   - if the vendor name in the JSON contains "Cargo", classify the category as 'software'

---
### JSON SCHEMAS
**If 'Invoice':**
{ "document_type": "Invoice", "extracted_data": { "client_name": "string|null", "invoice_amount": "float|null", "invoice_date": "YYYY-MM-DD|null", "category": "string|null", "vendor_name": "string|null" } }

**If 'Contract':**
{ "document_type": "Contract", "extracted_data": { "client_name": "string|null", "effective_date": "YYYY-MM-DD|null", "involved_parties": ["string"] } }

**If 'Email':**
{ "document_type": "Email", "extracted_data": { "sender": "string|null", "recipients": ["string"], "email_date": "YYYY-MM-DD|null" } }

**If 'Other':**
{ "document_type": "Other", "extracted_data": { "summary": "string" } }
---
Return *only* the JSON object.
"""

# --- 2. EXTRACTION LOGIC  ---
def extract_text_from_pdf_per_page(pdf_path: str) -> list[str]:
    """Extracts text using pdfplumber (digital) and OCR (scanned) combined."""
    page_texts = []
    
    try:
        with pdfplumber.open(pdf_path) as pdf:
            total_pages = len(pdf.pages)

        for i in range(total_pages):
            current_text = ""
            
            # 1. Try Digital Text if scanned pdf 
            try:
                with pdfplumber.open(pdf_path) as pdf:
                    digital = pdf.pages[i].extract_text(x_tolerance=1.0)
                    if digital: current_text += digital + "\n"
            except Exception: pass

            # 2. Try OCR if the pdf is scanned
            try:
                images = convert_from_path(pdf_path, first_page=i+1, last_page=i+1, dpi=400, grayscale=True)
                if images:
                    ocr = pytesseract.image_to_string(images[0], lang='eng')
                    if ocr: current_text += ocr + "\n"
            except Exception: pass

            page_texts.append(current_text.strip())

    except Exception as e:
        print(f"Error reading PDF: {e}")
        return []

    return page_texts

# --- 3. ANALYSIS LOGIC ---
def analyze_single_page_text(text: str, filename: str, page_num: int) -> dict:
    # Clean text
    clean_text = re.sub(r'\n+', '\n', text)
    clean_text = re.sub(r'[^\x00-\x7F]+', '', clean_text)
    top_lines = "\n".join(clean_text.splitlines()[:100])

    user_prompt = (
        f"Analyze page {page_num} of '{filename}':\n\n{top_lines}\n\n"
        "Classify and extract information according to the schemas. Return *only* the JSON object."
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
        return json.loads(response.choices[0].message.content)

    except Exception as e:
        print(f"LLM Error on page {page_num}: {e}")
        return {"document_type": "Error", "extracted_data": {}, "processing_errors": [str(e)], "page_number": page_num}

# --- 4. MAIN EXECUTION ---
def main():
    # --- PATH LOGIC ---
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(script_dir) # Takes one step up from script location
    input_folder = os.path.join(parent_dir, "bronze")
    output_folder = os.path.join(parent_dir, "gold")
    
    # Create folders
    os.makedirs(input_folder, exist_ok=True)
    os.makedirs(output_folder, exist_ok=True)

    print(f"--- PROCESSING PIPELINE ---")
    print(f"Looking for PDFs in: {input_folder}") 
    
    pdf_files = [f for f in os.listdir(input_folder) if f.endswith(".pdf")]
    
    if not pdf_files:
        print(f"❌ No PDF files found in '{input_folder}'.")
        return

    for pdf_file in pdf_files:
        print(f"\n📄 Processing: {pdf_file}")
        pdf_path = os.path.join(input_folder, pdf_file)
        
        # Run Extraction
        page_texts = extract_text_from_pdf_per_page(pdf_path)
        
        total_reimbursed = 0.0
        
        # Run Analysis per page
        for i, text in enumerate(page_texts):
            page_num = i + 1
            
            if not text.strip():
                result = {"filename": pdf_file, "page": page_num, "error": "No text found"}
            else:
                data = analyze_single_page_text(text, pdf_file, page_num)
                result = {"filename": pdf_file, "page_number": page_num, **data}
                
                # Sum for total reimbursed
                amt = result.get("extracted_data", {}).get("invoice_amount")
                cat = result.get("extracted_data", {}).get("category")
                if amt and cat and cat != "review this one":
                    total_reimbursed += float(amt)

            # Save Result
            out_name = f"{pdf_file.replace('.pdf', '')}_page{page_num}.json"
            with open(os.path.join(output_folder, out_name), 'w') as f:
                json.dump(result, f, indent=2)
            
            print(f"   -> Page {page_num} saved.")

        print(f"💰 Total Reimbursed for this file: ${total_reimbursed:.2f}")

if __name__ == "__main__":
    main()