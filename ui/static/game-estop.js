"use strict";

// Dùng chung cho các game: phím Esc trong iframe không tới được trang Studio,
// nên game phải tự gửi lệnh Dừng khẩn cấp (và báo rõ nếu lệnh không thành công).
(() => {
  const note = document.createElement("div");
  note.setAttribute("role", "alert");
  note.hidden = true;
  note.style.cssText = "position:fixed;top:10px;left:50%;transform:translateX(-50%);z-index:99;padding:9px 16px;border-radius:8px;font:700 14px 'Segoe UI',sans-serif;color:#fff;box-shadow:0 6px 20px #0008";
  document.body.append(note);
  let hideTimer = null;

  function show(text, color, keep) {
    clearTimeout(hideTimer);
    note.textContent = text;
    note.style.background = color;
    note.hidden = false;
    if (!keep) hideTimer = setTimeout(() => { note.hidden = true; }, 3000);
  }

  async function send() {
    if (window.parent !== window && window.parent.studioEstop) {
      if (!await window.parent.studioEstop()) throw new Error("xem thông báo trên Studio");
      return;
    }
    const r = await fetch("/api/estop", { method: "POST", body: "{}" });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `lỗi ${r.status}`);
  }

  window.addEventListener("keydown", async e => {
    if (e.key !== "Escape" || e.repeat) return;
    show("Đang gửi lệnh Dừng khẩn cấp…", "#b45309", true);
    const slow = setTimeout(() => show("DỪNG KHẨN CẤP CHƯA ĐƯỢC XÁC NHẬN — hãy ngắt nguồn 12V ngay!", "#b91c1c", true), 1500);
    try {
      await send();
      clearTimeout(slow);
      show("Đã gửi Dừng khẩn cấp tới cánh tay thật.", "#15803d");
    } catch (err) {
      clearTimeout(slow);
      show(`DỪNG KHẨN CẤP THẤT BẠI (${err.message}) — hãy ngắt nguồn 12V ngay!`, "#b91c1c", true);
    }
  }, true);
})();
