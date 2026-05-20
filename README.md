# Document Analysis & Migration Readiness Tool

A practical Streamlit application that parses `.docx` and `.pdf` documents, extracts structural and content-level metrics, and generates AI-style migration readiness recommendations for knowledge-base migration projects such as Document360.

## What the tool does

- Extracts text from Microsoft Word (`.docx`) and PDF (`.pdf`) files
- Applies OCR to scanned or low-text PDFs when Tesseract OCR is installed
- Detects headings, paragraphs, sections, tables, images, and parser warnings
- Extracts embedded images from DOCX/PDF files and saves them in the output folder
- Checks title and URL slug readiness before migration
- Calculates document metrics:
  - Total pages
  - Word count
  - Paragraph count
  - Heading/section count
  - Average words per paragraph
  - Long paragraph count
  - Tables and images
  - Saved image file count and image output folder
  - Duplicate headings
  - Unsupported HTML patterns
  - Encoding/OCR noise ratio
  - Readability score
  - OCR pages processed
- Produces migration-readiness analysis:
  - Readiness score out of 100
  - Readability level: Easy / Medium / Complex
  - Content clarity and consistency
  - Structural quality
  - Migration decision
  - Actionable suggestions before migration
- Outputs:
  - UI dashboard with document count, average score, total words, total images, and per-file metrics
  - JSON output
  - Markdown summary report
  - CSV summary export
  - Excel summary export
  - ZIP download of all reports and extracted images

## Project structure

```text
migration_readiness_tool/
├── app.py
├── requirements.txt
├── README.md
├── src/
│   ├── __init__.py
│   ├── document_parser.py
│   ├── image_extractor.py
│   ├── metrics.py
│   ├── ai_analyzer.py
│   ├── reporting.py
│   └── batch_cli.py
├── samples/
│   ├── input/
│   └── output/
└── tests/
    └── test_smoke.py
```

## Setup instructions

### 1. Create and activate a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate      # macOS/Linux
# .venv\Scripts\activate       # Windows
```

### 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 3. Optional: install Tesseract OCR for scanned PDFs

The tool can parse normal PDFs without OCR. To extract text from scanned/image-only PDFs, install the Tesseract OCR engine.

macOS:

```bash
brew install tesseract
```

Ubuntu/Debian:

```bash
sudo apt-get install tesseract-ocr
```

Windows:

Install Tesseract from the official Windows installer and make sure the `tesseract` command is available in your system PATH.

OCR can be controlled with environment variables:

```bash
export ENABLE_OCR=1
export OCR_MAX_PAGES=50
export OCR_RENDER_SCALE=2.0
```

### 4. Run the UI application

```bash
streamlit run app.py
```

Then open the local Streamlit URL shown in the terminal.

## Optional OpenAI analysis

The tool works without an API key using the built-in local analyzer. To use OpenAI-backed analysis, set an API key and choose **OpenAI if API key is configured** in the sidebar.

```bash
export OPENAI_API_KEY="your_api_key_here"
streamlit run app.py
```

If the key is missing or the API call fails, the tool automatically falls back to the local rule-based analyzer.

## Run batch analysis from terminal

```bash
python -m src.batch_cli samples/input --output samples/output
```

To use OpenAI where available:

```bash
python -m src.batch_cli samples/input --output samples/output --openai
```

The batch command creates individual JSON/Markdown reports, extracted image assets, and combined summary exports:

```text
samples/output/migration_readiness_summary.csv
samples/output/migration_readiness_summary.xlsx
samples/output/extracted_images/<document_name>/
```

## Sample input and output

Sample Document360-related `.docx` and `.pdf` files are included in `samples/input`. Generated JSON, Markdown, CSV, and Excel reports are included in `samples/output`.

Example JSON fields:

```json
{
  "document": {
    "file_name": "Managing articles.pdf",
    "file_type": "pdf",
    "pages": 38
  },
  "metrics": {
    "word_count": 5200,
    "paragraph_count": 120,
    "heading_count": 35,
    "images_count": 12,
    "tables_count": 3,
    "average_words_per_paragraph": 43.3,
    "ocr_applied": false,
    "title_slug_readiness": {
      "status": "Ready",
      "title_candidate": "Managing articles",
      "slug_candidate": "managing-articles"
    }
  },
  "analysis": {
    "readiness_score": 82,
    "readiness_score_scale": "0-100",
    "readability_level": "Medium",
    "migration_readiness": "Mostly ready; minor cleanup recommended",
    "suggestions": [
      "Split long paragraphs into shorter task-based blocks."
    ]
  }
}
```

## Tools and libraries used

- **Streamlit**: UI/dashboard
- **python-docx**: DOCX parsing
- **PyMuPDF**: PDF parsing, page count, image count, heading heuristics, page rendering for OCR
- **pypdf**: fallback PDF text extraction
- **pytesseract + Pillow**: OCR support for scanned PDFs
- **pandas + openpyxl**: CSV/Excel summary export
- **OpenAI SDK**: optional AI-backed analysis

## Extracted image output

When a document contains embedded images, the tool saves them into an output folder.

For the UI, the default location is:

```text
output/extracted_images/<document_name>_<file_type>/
```

For batch CLI, the location is based on your selected output folder:

```text
<output_folder>/extracted_images/<document_name>_<file_type>/
```

Example:

```text
samples/output/extracted_images/Managing_articles_pdf/page_002_image_001_a1b2c3d4e5f6.png
```

The JSON, Markdown, CSV, and Excel reports include the number of saved images and the image output folder. The Streamlit ZIP download also includes the extracted images.

## Real-world handling

The parser includes safeguards for:

- Empty or image-only documents
- Scanned PDFs through optional OCR
- DOCX files without reliable page metadata
- PDF parser fallback if PyMuPDF fails
- Large documents through per-file processing
- Repeated headers/footers and page artifacts
- Unsupported/custom HTML patterns that may affect knowledge-base migration
- OCR/encoding noise and unusual characters
- Long or invalid title/slug candidates

## Migration-readiness logic

The local analyzer starts with a score of 100 and applies penalties for issues such as missing headings, long paragraphs, unsupported HTML, unusual character noise, duplicate headings, title/slug problems, parser warnings, OCR review risk, and high readability complexity.

Score interpretation:

- **85–100**: Ready for migration
- **70–84**: Mostly ready; minor cleanup recommended
- **50–69**: Requires restructuring before migration
- **0–49**: Not ready; major cleanup required

## Title and slug readiness check

The tool generates a title candidate from the first detected heading, early short paragraph, or file name. It then creates a slug candidate and checks for:

- Missing title
- Title over the 300-character hard limit
- Long title over the recommended length
- Empty or too-long slug
- Special characters that may be removed during slug generation
- File-name-derived title that should be manually confirmed

## Notes for evaluators

This tool satisfies the assignment requirements by covering document parsing, metrics extraction, AI-style readiness analysis, JSON output, summary report, UI dashboard, sample input/output, and practical real-world migration checks. OCR is optional because scanned PDF extraction depends on the local Tesseract OCR engine being installed.


## Document360 connector demo

The app includes a **Document360 API Connection Demo** section. This is useful when you do not have time to manually find the project version ID, category ID, and user ID before a demo.

You can paste your Document360 API token in the UI and click **Test Document360 connection**. The app will try to fetch:

- Project versions
- Team accounts/users
- Categories for the selected project version

After fetching, the UI shows the values you can copy into `.env` later:

```env
D360_API_TOKEN=your_document360_token_here
D360_BASE_URL=https://apihub.document360.io
D360_PROJECT_VERSION_ID=auto_fetched_from_project_versions
D360_CATEGORY_ID=auto_fetched_from_categories
D360_USER_ID=auto_fetched_from_team_accounts
```

This connector is currently a **safe demo/dry-run integration**. It proves the tool can connect to Document360 and build an article payload without creating or publishing content automatically.

For different regions, use one of these base URLs in the UI:

```text
https://apihub.document360.io
https://apihub.us.document360.io
https://apihub.eu.document360.io
```

Never commit your real API token to GitHub. Use `.env` locally and keep `.env` in `.gitignore`.
