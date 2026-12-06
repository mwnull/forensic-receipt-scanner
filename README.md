# Forensic Financial Document Scanner

An open-source forensic engine for detecting fraud in receipts, paystubs, and invoices. Uses AI vision to catch what human reviewers miss.

## Features
- **Math Verification:** Automatically sums line items and compares them to the total.
- **Paystub Analysis:** Checks if Gross Pay minus Deductions equals Net Pay, and validates YTD totals.
- **Metadata Forensics:** Flags missing EXIF data (screenshots/AI) or suspicious software tags.
- **Hidden Text Detection:** Scans PDFs for invisible white text or tiny fonts.
- **Perceptual Hashing:** Generates visual fingerprints to catch the same receipt submitted multiple times.
- **Risk Scoring:** Ranks every document 1-100 and provides bounding-box evidence of the fraud.
- **Audit Trail:** Every scan gets a unique UUID and timestamp.

## How to use
1. `pip install -r requirements.txt`
2. Drop your receipts and paystubs into the `receipts/` folder.
3. Run `python3 batch_scanner.py`
4. Review the `flagged_receipts.csv` output.

## Need a secure, hosted version for your team?
I build custom deployments for insurance companies, lenders, and expense teams. 
[Contact me here](mailto:matthewwhite91@yahoo.com) to set up a free audit.

## Disclaimer
This tool is for authorized forensic analysis and fraud detection. Do not use it to generate fake documents.

