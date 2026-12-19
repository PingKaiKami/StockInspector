"""把 styles.html 的十種風格輸出成 PNG，並合成一張總覽。用法: python render.py [編號...]"""
import io, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from selenium import webdriver

HERE = Path(__file__).resolve().parent
OUT = HERE / "styles"
ids = [int(a) for a in sys.argv[1:]] or list(range(1, 11))
sys.stdout.reconfigure(encoding="utf-8")
OUT.mkdir(exist_ok=True)
options = webdriver.ChromeOptions()
options.add_argument("--headless=new")
driver = webdriver.Chrome(options=options)
try:
    driver.set_script_timeout(60)
    driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                           {"width": 1440, "height": 900, "deviceScaleFactor": 1.5, "mobile": False})
    for i in ids:
        driver.get(f"{(HERE / 'styles.html').as_uri()}?s={i}")
        info = driver.execute_async_script(
            "const d=arguments[0];window.ready.then(d,e=>d({error:String(e)}))")
        print(i, info)
        if "error" in info:
            raise SystemExit(1)
        for old in OUT.glob(f"{i:02d}_*.png"):
            old.unlink()
        (OUT / f"{i:02d}_{info['name']}.png").write_bytes(driver.get_screenshot_as_png())
finally:
    driver.quit()

files = sorted(f for f in OUT.glob("[0-9][0-9]_*.png") if not f.name.startswith("00_"))
if len(files) == 10:
    W, H, G, L = 960, 600, 32, 56
    sheet = Image.new("RGB", (2 * W + 3 * G, 5 * (H + L) + G), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("msjhbd.ttc", 30)
    for k, file in enumerate(files):
        x, y = G + k % 2 * (W + G), k // 2 * (H + L)
        draw.text((x, y + 10), file.stem.replace("_", "  "), "#111", font)
        sheet.paste(Image.open(file).convert("RGB").resize((W, H), Image.LANCZOS), (x, y + L))
    sheet.save(OUT / "00_總覽.png")
