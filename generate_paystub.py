from PIL import Image, ImageDraw

img = Image.new('RGB', (600, 400), color='white')
d = ImageDraw.Draw(img)

# Header
d.text((20, 20), "ACME CORP PAYROLL", fill='black')
d.text((20, 50), "Employee: John Doe", fill='black')
d.text((20, 70), "Pay Period: 01/01/2026 - 01/15/2026", fill='black')

# Earnings
d.text((20, 120), "Gross Pay: $5,000.00", fill='black')

# Taxes/Deductions
d.text((20, 160), "Federal Tax: $800.00", fill='black')
d.text((20, 180), "State Tax: $200.00", fill='black')
d.text((20, 200), "Social Security: $310.00", fill='black')
d.text((20, 220), "Medicare: $72.50", fill='black')

# Net Pay (The Math is WRONG. 5000 - 800 - 200 - 310 - 72.50 = 3617.50)
d.text((20, 280), "Net Pay: $4,500.00", fill='black') 

# YTD (Year to Date) - Also wrong for the period
d.text((20, 320), "YTD Gross: $5,000.00", fill='black')
d.text((20, 340), "YTD Net: $4,500.00", fill='black')

img.save('receipts/receipt_5_fake_paystub.png')
print("Created receipt_5_fake_paystub.png")
