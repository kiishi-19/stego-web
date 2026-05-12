// ---------- Helpers ----------
const $ = (id) => document.getElementById(id);

function humanBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

// ---------- Tabs ----------
document.querySelectorAll('.tab').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    tab.classList.add('active');
    $(`${tab.dataset.tab}-panel`).classList.add('active');
  });
});

// ---------- Drop zones ----------
function wireDrop(dropId, inputId, nameId, onFile) {
  const drop = $(dropId);
  const input = $(inputId);
  const name = $(nameId);

  drop.addEventListener('click', () => input.click());
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('dragover'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('dragover'));
  drop.addEventListener('drop', e => {
    e.preventDefault();
    drop.classList.remove('dragover');
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      handleFile(e.dataTransfer.files[0]);
    }
  });
  input.addEventListener('change', () => {
    if (input.files.length) handleFile(input.files[0]);
  });

  function handleFile(file) {
    name.textContent = file.name;
    if (onFile) onFile(file);
  }
}

// ---------- State ----------
let encodeFile = null;
let decodeFile = null;

// ---------- Encode tab ----------
wireDrop('encode-drop', 'encode-file', 'encode-file-name', async (file) => {
  encodeFile = file;
  $('encode-meta').textContent = `${humanBytes(file.size)} • ${file.type || 'unknown type'}`;
  $('encode-warning').classList.add('hidden');

  // Ask backend for capacity + format warning
  const fd = new FormData();
  fd.append('image', file);
  try {
    const res = await fetch('/info', { method: 'POST', body: fd });
    const data = await res.json();
    if (data.capacity_bytes !== undefined) {
      $('encode-meta').textContent =
        `${humanBytes(file.size)} • ${data.width}×${data.height} ${data.format} • ` +
        `capacity ~${data.capacity_bytes.toLocaleString()} bytes (uncompressed)`;
    }
    if (data.warning) {
      $('encode-warning').textContent = `Heads up: ${data.warning}`;
      $('encode-warning').classList.remove('hidden');
    }
  } catch {}
});

// Live char counter
const msgInput = $('encode-message');
msgInput.addEventListener('input', () => {
  const len = msgInput.value.length;
  $('encode-counter').textContent = `${len.toLocaleString()} chars`;
});

$('encode-btn').addEventListener('click', async () => {
  const status = $('encode-status');
  const stats = $('encode-stats');
  const message = msgInput.value;
  const compress = $('encode-compress').checked;

  status.className = 'status'; status.textContent = '';
  stats.classList.add('hidden'); stats.innerHTML = '';

  if (!encodeFile) { status.className = 'status error'; status.textContent = 'Pick an image first.'; return; }
  if (!message)    { status.className = 'status error'; status.textContent = 'Type a message to hide.'; return; }

  const fd = new FormData();
  fd.append('image', encodeFile);
  fd.append('message', message);
  fd.append('compress', compress ? '1' : '0');

  status.textContent = 'Encoding...';
  const btn = $('encode-btn'); btn.disabled = true;

  try {
    const res = await fetch('/encode', { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'Encoding failed');
    }
    const raw       = parseInt(res.headers.get('X-Raw-Bytes') || '0', 10);
    const stored    = parseInt(res.headers.get('X-Stored-Bytes') || '0', 10);
    const compressed = res.headers.get('X-Compressed') === '1';
    const outSize   = parseInt(res.headers.get('X-Output-Size') || '0', 10);

    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'hidden.png'; a.click();
    URL.revokeObjectURL(url);

    status.className = 'status ok';
    status.textContent = 'Done. Downloaded hidden.png';

    const ratio = raw > 0 ? ((1 - stored / raw) * 100).toFixed(1) : '0.0';
    const sizeDelta = encodeFile.size > 0
      ? `${humanBytes(encodeFile.size)} → ${humanBytes(outSize)} ` +
        `(${outSize >= encodeFile.size ? '+' : ''}${(((outSize - encodeFile.size) / encodeFile.size) * 100).toFixed(1)}%)`
      : humanBytes(outSize);

    stats.innerHTML = `
      <strong>Payload</strong><br>
      Raw message: ${raw.toLocaleString()} bytes<br>
      Stored in image: ${stored.toLocaleString()} bytes
      ${compressed ? `(zlib saved ${ratio}%)` : '(uncompressed)'}<br>
      <strong>Image size</strong><br>
      ${sizeDelta}
    `;
    stats.classList.remove('hidden');
  } catch (e) {
    status.className = 'status error';
    status.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
});

// ---------- Decode tab ----------
wireDrop('decode-drop', 'decode-file', 'decode-file-name', (file) => {
  decodeFile = file;
});

$('decode-btn').addEventListener('click', async () => {
  const status = $('decode-status');
  const output = $('decode-output');
  status.className = 'status'; status.textContent = '';
  output.value = '';

  if (!decodeFile) { status.className = 'status error'; status.textContent = 'Pick an image first.'; return; }

  const fd = new FormData();
  fd.append('image', decodeFile);
  status.textContent = 'Decoding...';
  const btn = $('decode-btn'); btn.disabled = true;

  try {
    const res = await fetch('/decode', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Decoding failed');
    output.value = data.message;
    status.className = 'status ok';
    const info = data.info || {};
    status.textContent =
      `Decoded ${info.raw_bytes ?? data.message.length} bytes` +
      (info.compressed ? ` (from ${info.stored_bytes} stored)` : '');
  } catch (e) {
    status.className = 'status error';
    status.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
});

$('copy-btn').addEventListener('click', async () => {
  const out = $('decode-output');
  if (!out.value) return;
  try {
    await navigator.clipboard.writeText(out.value);
    const btn = $('copy-btn');
    const orig = btn.textContent;
    btn.textContent = 'Copied!';
    setTimeout(() => { btn.textContent = orig; }, 1200);
  } catch {
    out.select();
    document.execCommand('copy');
  }
});
