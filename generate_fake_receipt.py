from PIL import Image, ImageDraw

img = Image.new('RGB', (400, 300), color='white')
d = ImageDraw.Draw(img)

# Visible text with BAD math
d.text((10, 10), "ACME HARDWARE", fill='black')
d.text((10, 50), "Hammer: $15.00", fill='black')
d.text((10, 70), "Nails: $10.00", fill='black')
d.text((10, 90), "Paint: $25.00", fill='black')
d.text((10, 130), "TOTAL: $40.00", fill='black') # Math is wrong (15+10+25 = 50)

img.save('fake_receipt.png')
print("Created fake_receipt.png")
