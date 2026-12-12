from PIL import Image

icon = Image.open(r"WE-Gaming/_internal/hossgaming/assets/icons/we-gaming.ico")
icon.size = (256, 256)
icon = icon.convert("RGBA").resize((72, 72), Image.LANCZOS)
canvas = Image.new("RGBA", (96, 96), (16, 18, 20, 255))
canvas.alpha_composite(icon, (12, 12))
canvas.convert("RGB").save(r"installer/we-gaming-logo.bmp")
