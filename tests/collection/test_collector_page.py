"""Trang trạm thu trên Edge, tay và camera mô phỏng: test_collector_page.py <thư mục tạm>"""
import subprocess,time,urllib.request,json,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE=Path(__file__).resolve().parent; W=Path(sys.argv[1]).resolve(); W.mkdir(parents=True,exist_ok=True)
U="http://127.0.0.1:8801"
srv=subprocess.Popen([str(HERE.parents[1]/".venv-ai/Scripts/python.exe"),str(HERE/"serve_sim.py"),str(W/"raw_ui"),"8801"],stdout=open(W/"ui_srv.log","w"),stderr=subprocess.STDOUT)
try:
    for _ in range(300):
        try: urllib.request.urlopen(U+"/api/status",timeout=2); break
        except OSError: time.sleep(.1)
    with sync_playwright() as p:
        b=p.chromium.launch(channel="msedge",headless=True); pg=b.new_page(viewport={"width":1280,"height":760})
        errs=[]; pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None); pg.on("pageerror",lambda e: errs.append(str(e)))
        st=lambda: json.loads(urllib.request.urlopen(U+"/api/status").read())
        vis=lambda t: pg.get_by_text(t).first.wait_for(state="visible",timeout=60000)
        pg.goto(U); vis("Kết nối thiết bị"); pg.screenshot(path=W/"u1.png")
        pg.click("#connect"); vis("Bắt đầu buổi thu"); pg.fill("#operator","Lan 1 2"); pg.screenshot(path=W/"u2.png"); pg.press("#operator","Enter")
        vis("Bật điều khiển"); pg.click("[data-source=leader]"); pg.wait_for_selector("#start:not([disabled])",timeout=20000); pg.screenshot(path=W/"u3.png")
        pg.locator("body").click(position={"x":5,"y":700}); pg.keyboard.press("Space"); vis("Kết thúc lượt"); time.sleep(4); pg.screenshot(path=W/"u4.png")
        pg.keyboard.press("Space"); vis("có thành công không"); pg.fill("#note","12 note"); assert st()["state"]=="labeling"; pg.screenshot(path=W/"u5.png")
        pg.click("[data-success=true]"); pg.wait_for_selector("#start",state="visible",timeout=30000); time.sleep(.6); s=st(); print(s["progress"],pg.locator(".spot[aria-pressed=true]").inner_text().split())
        # focused button + Space must not double-trigger
        pg.wait_for_selector("#start:not([disabled])"); pg.focus("#start"); pg.keyboard.press("Space"); time.sleep(.7); assert st()["state"]=="recording",st()["state"]
        pg.keyboard.press("Escape"); time.sleep(.6); s=st(); print("estop",s["estopped"],s["state"]); pg.keyboard.press("Backspace"); vis("Đã dừng khẩn"); pg.screenshot(path=W/"u6.png")
        pg.click("#estop-reset"); vis("Bật điều khiển"); pg.focus("#operator") if pg.is_visible("#operator") else None
        pg.set_viewport_size({"width":420,"height":800}); time.sleep(.3); print("overflow",pg.evaluate("document.documentElement.scrollWidth>innerWidth"))
        pg.click("#disconnect"); vis("Kết nối thiết bị"); print("errors",errs); b.close()
    print("UI OK")
finally: subprocess.run(["taskkill","/F","/T","/PID",str(srv.pid)],capture_output=True)
