"use strict";

// สถานะฝั่ง client
let devices = [];
let sortKey = "ip";
let sortAsc = true;
let pollTimer = null;

const $ = (sel) => document.querySelector(sel);

// -------------------------------------------------------------------------
// เรียก API
// -------------------------------------------------------------------------
async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok && res.status !== 409) {
    throw new Error(`HTTP ${res.status}`);
  }
  return res.json();
}

async function loadStatus() {
  try {
    const s = await api("/api/status");
    if (s.default_cidr && !$("#cidr").value) $("#cidr").value = s.default_cidr;
    if (s.local_ip) $("#localIp").textContent = "เครื่องนี้: " + s.local_ip;
    return s;
  } catch (e) {
    return null;
  }
}

async function loadDevices() {
  const data = await api("/api/devices");
  devices = data.devices || [];
  renderTypeFilter();
  render();
}

async function loadStats() {
  const s = await api("/api/stats");
  renderStats(s);
  if (s.last_scan) {
    const d = new Date(s.last_scan * 1000);
    $("#lastScan").textContent = "สแกนล่าสุด: " + d.toLocaleString("th-TH");
  }
}

async function startScan() {
  const cidr = $("#cidr").value.trim() || null;
  const btn = $("#scanBtn");
  btn.disabled = true;
  try {
    await api("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cidr }),
    });
    pollProgress();
  } catch (e) {
    btn.disabled = false;
    alert("เริ่มสแกนไม่สำเร็จ: " + e.message);
  }
}

function pollProgress() {
  $("#progress").classList.remove("hidden");
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    const s = await api("/api/status");
    const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
    $("#progressFill").style.width = pct + "%";
    $("#progressText").textContent =
      `กำลังสแกน ${s.cidr || ""} — ${s.done}/${s.total} (${pct}%)`;
    if (!s.running) {
      clearInterval(pollTimer);
      $("#progress").classList.add("hidden");
      $("#scanBtn").disabled = false;
      if (s.error) alert("สแกนผิดพลาด: " + s.error);
      await loadDevices();
      await loadStats();
    }
  }, 500);
}

async function removeDevice(ip) {
  if (!confirm(`ลบอุปกรณ์ ${ip} ออกจากรายการ?`)) return;
  await api("/api/device/" + encodeURIComponent(ip), { method: "DELETE" });
  await loadDevices();
  await loadStats();
}

// -------------------------------------------------------------------------
// การแสดงผล
// -------------------------------------------------------------------------
function renderStats(s) {
  const cards = [
    { cls: "total", value: s.total, label: "อุปกรณ์ทั้งหมด" },
    { cls: "online", value: s.online, label: "ออนไลน์" },
    { cls: "offline", value: s.offline, label: "ออฟไลน์" },
  ];
  const types = Object.entries(s.by_type || {}).sort((a, b) => b[1] - a[1]);
  const topType = types.length ? `${types[0][0]} (${types[0][1]})` : "-";
  cards.push({ cls: "", value: topType, label: "ชนิดที่พบมากสุด", small: true });

  $("#stats").innerHTML = cards
    .map(
      (c) => `<div class="stat-card ${c.cls}">
        <div class="value" ${c.small ? 'style="font-size:20px"' : ""}>${c.value ?? 0}</div>
        <div class="label">${c.label}</div>
      </div>`
    )
    .join("");
}

function renderTypeFilter() {
  const sel = $("#typeFilter");
  const current = sel.value;
  const typeSet = [...new Set(devices.map((d) => d.device_type))].sort();
  sel.innerHTML =
    '<option value="">ทุกชนิดอุปกรณ์</option>' +
    typeSet.map((t) => `<option value="${t}">${t}</option>`).join("");
  sel.value = current;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function filteredSorted() {
  const q = $("#search").value.trim().toLowerCase();
  const typeF = $("#typeFilter").value;
  const statusF = $("#statusFilter").value;

  let rows = devices.filter((d) => {
    if (typeF && d.device_type !== typeF) return false;
    if (statusF === "online" && !d.is_online) return false;
    if (statusF === "offline" && d.is_online) return false;
    if (q) {
      const hay = `${d.ip} ${d.hostname} ${d.mac} ${d.vendor} ${d.device_type}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    let va = a[sortKey], vb = b[sortKey];
    if (sortKey === "ip") {
      va = a.ip.split(".").map((n) => +n);
      vb = b.ip.split(".").map((n) => +n);
      for (let i = 0; i < 4; i++) {
        if (va[i] !== vb[i]) return sortAsc ? va[i] - vb[i] : vb[i] - va[i];
      }
      return 0;
    }
    if (sortKey === "open_ports") { va = (a.open_ports || []).length; vb = (b.open_ports || []).length; }
    if (sortKey === "response_ms") { va = a.response_ms ?? 1e9; vb = b.response_ms ?? 1e9; }
    if (va == null) va = "";
    if (vb == null) vb = "";
    if (va < vb) return sortAsc ? -1 : 1;
    if (va > vb) return sortAsc ? 1 : -1;
    return 0;
  });
  return rows;
}

function render() {
  const rows = filteredSorted();
  const body = $("#deviceBody");
  const empty = $("#empty");

  if (!devices.length) {
    body.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  body.innerHTML = rows
    .map((d) => {
      const ports = (d.open_ports || [])
        .map((p) => {
          const svc = (d.services && d.services[p]) || "";
          return `<span class="port-chip" title="${escapeHtml(svc)}">${p}</span>`;
        })
        .join("");
      const rt = d.response_ms == null ? "-" : d.response_ms === 0 ? "TCP" : d.response_ms + " ms";
      const status = d.is_online
        ? '<span class="badge online"><span class="dot online"></span>ออนไลน์</span>'
        : '<span class="badge offline"><span class="dot offline"></span>ออฟไลน์</span>';
      return `<tr>
        <td class="mono">${escapeHtml(d.ip)}</td>
        <td>${escapeHtml(d.hostname) || '<span style="color:var(--text-dim)">-</span>'}</td>
        <td class="mono">${escapeHtml(d.mac) || "-"}</td>
        <td>${escapeHtml(d.vendor) || '<span style="color:var(--text-dim)">-</span>'}</td>
        <td><span class="type-tag">${escapeHtml(d.device_type)}</span></td>
        <td>${ports || '<span style="color:var(--text-dim)">-</span>'}</td>
        <td class="mono">${rt}</td>
        <td>${status}</td>
        <td><button class="row-remove" title="ลบ" data-ip="${escapeHtml(d.ip)}">✕</button></td>
      </tr>`;
    })
    .join("");

  body.querySelectorAll(".row-remove").forEach((btn) => {
    btn.addEventListener("click", () => removeDevice(btn.dataset.ip));
  });
}

// -------------------------------------------------------------------------
// เชื่อม event
// -------------------------------------------------------------------------
function init() {
  $("#scanBtn").addEventListener("click", startScan);
  $("#search").addEventListener("input", render);
  $("#typeFilter").addEventListener("change", render);
  $("#statusFilter").addEventListener("change", render);
  $("#cidr").addEventListener("keydown", (e) => {
    if (e.key === "Enter") startScan();
  });

  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (sortKey === key) sortAsc = !sortAsc;
      else { sortKey = key; sortAsc = true; }
      render();
    });
  });

  loadStatus();
  loadDevices();
  loadStats();

  // ถ้าเปิดหน้ามาแล้วมีการสแกนค้างอยู่ ให้ต่อ progress
  api("/api/status").then((s) => { if (s.running) pollProgress(); });
}

document.addEventListener("DOMContentLoaded", init);
