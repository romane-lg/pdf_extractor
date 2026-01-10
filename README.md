# PDF Extractor
A multi-layer PDF extraction tool designed to process, parse, and analyze PDF documents for business expense reimbursement using OCR, PDF parsing, and OpenAI's API.

## Project Structure

The project follows a **three-layer architecture**:

1. **Bronze**: Raw PDF files  
   - This folder contains the original PDF documents.  
   - Can include scanned PDFs or digitally generated PDFs.

2. **Silver**: Code and processing scripts  
   - Contains Python scripts for parsing PDFs.  
   - Uses **OCR** for scanned PDFs (converts images to text) and **PDFPlumber** for direct text extraction from standard PDFs.  
   - Connected to **OpenAI API** to extract and analyze relevant information automatically.

3. **Gold**: Cleaned output  
   - Stores processed and structured data.  
   - Includes categorized business expenses, highlighting which expenses are reimbursable and which are not.

## How It Works

1. **PDF Detection**  
   - Checks whether the PDF is scanned or digitally generated.

2. **Text Extraction**  
   - **Scanned PDFs**: Uses OCR to convert images into readable text.  
   - **Digital PDFs**: Uses PDFPlumber to extract text directly.

3. **Expense Analysis**  
   - Processes the extracted text using OpenAI API.  
   - Uses a prompt to categorize expenses into reimbursable and non-reimbursable categories.  
   - Generates structured output for accounting or reimbursement workflows.

## Dependencies

- Python 3.x  
- `pdfplumber`  
- `pytesseract` (OCR engine)  
- `Pillow` (image processing)  
- `openai` (API connection)  

Install dependencies using:

```bash
pip install pdfplumber pytesseract Pillow openai
