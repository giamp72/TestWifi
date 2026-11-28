let currentJobId = null;
let pollInterval = null;

async function loadNetworkInfo() {
    try {
        const resp = await fetch('/api/my_ip');
        const data = await resp.json();
        if (data.ip) {
            document.getElementById('networkInfo').style.display = 'block';
            document.getElementById('networkInfo').innerHTML = 
                '<strong>IP Server:</strong> ' + data.ip + ' | <strong>Rete rilevata:</strong> ' + data.network;
            document.getElementById('network').placeholder = data.network;
        }
    } catch (e) {
        console.error('Errore caricamento IP:', e);
    }
}

async function startScan() {
    const btnScan = document.getElementById('btnScan');
    const btnCancel = document.getElementById('btnCancel');
    const btnExport = document.getElementById('btnExport');
    const status = document.getElementById('status');
    const progress = document.getElementById('progress');
    const progressBar = document.getElementById('progressBar');
    const emptyMessage = document.getElementById('emptyMessage');
    
    btnScan.disabled = true;
    btnCancel.disabled = false;
    btnExport.disabled = true;
    document.getElementById('btnText').textContent = 'Scansione in corso...';
    
    status.style.display = '';  // cancelScan() la nasconde
    status.className = 'status running';
    status.innerHTML = '<span class="spinner"></span>Scansione in corso...';
    progress.classList.add('running');
    progressBar.style.width = '10%';
    emptyMessage.style.display = 'none';
    
    const params = {
        network: document.getElementById('network').value || null,
        timeout: parseInt(document.getElementById('timeout').value),
        workers: parseInt(document.getElementById('workers').value),
        oui_file: document.getElementById('ouiFile').value || null,
        no_dns: document.getElementById('noDns').checked,
        max_hosts: parseInt(document.getElementById('maxHosts').value),
        detect_roborock: document.getElementById('detectRoborock').checked,
        detect_lg: document.getElementById('detectLg').checked
    };
    
    try {
        const resp = await fetch('/api/scan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(params)
        });
        const data = await resp.json();
        if (!resp.ok || !data.job_id) {
            showError(data.error || ('HTTP ' + resp.status));
            return;
        }
        currentJobId = data.job_id;

        if (pollInterval) clearInterval(pollInterval);
        pollInterval = setInterval(checkStatus, 1000);
        progressBar.style.width = '30%';
    } catch (e) {
        showError('Errore avvio scansione: ' + e.message);
    }
}

async function checkStatus() {
    if (!currentJobId) return;
    
    try {
        const resp = await fetch('/api/scan/' + currentJobId);
        const job = await resp.json();
        
        const progressBar = document.getElementById('progressBar');
        const status = document.getElementById('status');
        
        if (job.status === 'running') {
            progressBar.style.width = Math.min(90, parseInt(progressBar.style.width) + 10) + '%';
        } else if (job.status === 'completed') {
            clearInterval(pollInterval);
            pollInterval = null;
            showResults(job);
        } else if (job.status === 'error') {
            clearInterval(pollInterval);
            pollInterval = null;
            showError(job.error || 'Errore sconosciuto');
        }
    } catch (e) {
        console.error('Errore poll:', e);
    }
}

function showResults(job) {
    const btnScan = document.getElementById('btnScan');
    const btnCancel = document.getElementById('btnCancel');
    const btnExport = document.getElementById('btnExport');
    const status = document.getElementById('status');
    const progress = document.getElementById('progress');
    const progressBar = document.getElementById('progressBar');
    const emptyMessage = document.getElementById('emptyMessage');
    const tbody = document.getElementById('resultsBody');
    const deviceCount = document.getElementById('deviceCount');
    
    btnScan.disabled = false;
    btnCancel.disabled = true;
    btnExport.disabled = job.devices.length === 0;
    document.getElementById('btnText').textContent = 'Avvia Scansione';
    progress.classList.remove('running');
    progressBar.style.width = '100%';
    
    // Conta Roborock e LG trovati
    const roborockCount = job.devices.filter(d => d.is_roborock).length;
    const lgCount = job.devices.filter(d => d.is_lg).length;
    let statusMsg = 'Scansione completata: ' + job.count + ' dispositivi trovati';
    if (roborockCount > 0) {
        statusMsg += ' | 🤖 ' + roborockCount + ' Roborock/Xiaomi rilevati!';
    }
    if (lgCount > 0) {
        statusMsg += ' | 📺 ' + lgCount + ' LG Electronics rilevati!';
    }
    
    status.className = 'status completed';
    status.innerHTML = statusMsg;
    
    tbody.innerHTML = '';
    if (job.devices.length === 0) {
        emptyMessage.style.display = 'block';
        deviceCount.textContent = '';
    } else {
        emptyMessage.style.display = 'none';
        deviceCount.textContent = '(' + job.count + ')';
        job.devices.forEach(d => {
            const tr = document.createElement('tr');
            const macClass = d.notes.includes('MAC privato') ? 'mac-random' : '';
            const pingClass = d.ping === 'sì' ? 'ping-yes' : 'ping-no';
            const roborockClass = d.is_roborock ? 'roborock-yes' : 'roborock-no';
            const roborockText = d.is_roborock ? '🤖 SÌ' : 'no';
            const lgClass = d.is_lg ? 'lg-yes' : 'lg-no';
            const lgText = d.is_lg ? '📺 SÌ' : 'no';
            // textContent: hostname/vendor/notes arrivano dalla rete, non vanno interpretati come HTML
            [
                [d.ip, ''],
                [d.mac, macClass],
                [roborockText, roborockClass],
                [lgText, lgClass],
                [d.vendor, ''],
                [d.hostname, ''],
                [d.ping, pingClass],
                [d.notes, 'text-muted'],
            ].forEach(([text, cls]) => {
                const td = document.createElement('td');
                if (cls) td.className = cls;
                td.textContent = text;
                tr.appendChild(td);
            });
            // Evidenzia la riga se è un Roborock o LG
            if (d.is_roborock) {
                tr.style.backgroundColor = '#e8f5e9';
                tr.style.fontWeight = 'bold';
            } else if (d.is_lg) {
                tr.style.backgroundColor = '#e3f2fd';
                tr.style.fontWeight = 'bold';
            }
            tbody.appendChild(tr);
        });
    }
    
    window.lastScanResults = job.devices;
    checkRoborockInResults(job.devices);
}

function showError(msg) {
    const btnScan = document.getElementById('btnScan');
    const btnCancel = document.getElementById('btnCancel');
    const status = document.getElementById('status');
    const progress = document.getElementById('progress');
    
    btnScan.disabled = false;
    btnCancel.disabled = true;
    document.getElementById('btnText').textContent = 'Avvia Scansione';
    progress.classList.remove('running');
    
    status.style.display = '';
    status.className = 'status error';
    status.textContent = 'Errore: ' + msg;
}

function cancelScan() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
    currentJobId = null;
    
    const btnScan = document.getElementById('btnScan');
    const btnCancel = document.getElementById('btnCancel');
    const status = document.getElementById('status');
    const progress = document.getElementById('progress');
    
    btnScan.disabled = false;
    btnCancel.disabled = true;
    document.getElementById('btnText').textContent = 'Avvia Scansione';
    progress.classList.remove('running');
    
    status.className = 'status';
    status.style.display = 'none';
}

function exportCSV() {
    const results = window.lastScanResults;
    if (!results || results.length === 0) return;
    
    const headers = ['IP', 'MAC', 'Roborock', 'LG', 'Produttore', 'Nome Host', 'Ping', 'Note'];
    const rows = results.map(d => 
        [d.ip, d.mac, d.is_roborock ? 'SÌ' : 'no', d.is_lg ? 'SÌ' : 'no', d.vendor, d.hostname, d.ping, d.notes]
            .map(v => '"' + String(v).replace(/"/g, '""') + '"').join(',')
    );
    const csv = [headers.join(','), ...rows].join('\n');
    
    // BOM: Excel apre correttamente gli accenti
    const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8;' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'scan_wifi_' + new Date().toISOString().slice(0,10) + '.csv';
    link.click();
}

loadNetworkInfo();

// ============================================================
// TV LG Control Functions
// ============================================================

let tvConnected = false;

const TV_CONTROL_IDS = ['btnTvPowerOff', 'btnTvApps', 'btnTvNetflix', 'btnTvYoutube', 'tvVolume', 'tvMute',
     'btnTvChUp', 'btnTvChDown', 'btnTvChGo', 'btnTvChannels', 'tvChannelNumber'];

function setTvControlsEnabled(enabled) {
    TV_CONTROL_IDS.forEach(id => { document.getElementById(id).disabled = !enabled; });
}

async function loadTVStatus() {
    try {
        const config = getTVConfig();
        const resp = await fetch('/api/tv/status', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        
        const panel = document.getElementById('tvControlPanel');
        const statusDiv = document.getElementById('tvStatus');
        
        panel.style.display = 'block';
        
        statusDiv.style.display = 'block';
        statusDiv.innerHTML = 
            '<strong>TV LG:</strong> ' + data.ip + ' (' + data.mac + ')' +
            (data.has_client_key ? ' | Client Key configurata' : ' | Pairing richiesto') +
            (data.connected ? ' | 🟢 Connessa' : ' | 🔴 Non connessa');
        
        // Aggiorna campi UI con valori dal server (possono essere diversi se config non salvata)
        document.getElementById('tvIp').value = data.ip;
        document.getElementById('tvMac').value = data.mac;
        
        setTvControlsEnabled(data.connected);
        
        tvConnected = data.connected;
        
        if (data.connected) {
            tvGetVolume();
            tvRefreshChannel();
        }
    } catch (e) {
        console.error('Errore caricamento stato TV:', e);
    }
}

async function tvWake() {
    const btn = document.getElementById('btnTvWake');
    const msg = document.getElementById('tvMsg');
    const config = getTVConfig();
    
    btn.disabled = true;
    btn.textContent = 'Invio...';
    msg.style.display = 'none';
    
    try {
        const resp = await fetch('/api/tv/wake', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        
        if (data.success) {
            showTvMsg('success', data.message + ' - Attendi 10-30s per accensione');
        } else {
            showTvMsg('error', data.error);
        }
    } catch (e) {
        showTvMsg('error', 'Errore: ' + e.message);
    } finally {
        btn.disabled = false;
        btn.textContent = '🔌 Accendi (Wake on LAN)';
    }
}

async function tvGetVolume() {
    try {
        const resp = await fetch('/api/tv/get_volume', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(getTVConfig())
        });
        const data = await resp.json();
        if (data.success) {
            if (typeof data.volume === 'number') {
                document.getElementById('tvVolume').value = data.volume;
                document.getElementById('tvVolumeLabel').value = data.volume;
            }
            if (typeof data.muted === 'boolean') {
                document.getElementById('tvMute').checked = data.muted;
            }
        }
    } catch (e) {
        console.error('Errore lettura volume:', e);
    }
}

// Funzione per ottenere IP e MAC correnti dall'UI
function getTVConfig() {
    return {
        ip: document.getElementById('tvIp').value.trim(),
        mac: document.getElementById('tvMac').value.trim()
    };
}

async function tvSaveConfig() {
    const btn = document.getElementById('btnTvSaveConfig');
    const msg = document.getElementById('tvMsg');
    const config = getTVConfig();
    
    if (!config.ip || !config.mac) {
        showTvMsg('error', 'IP e MAC sono obbligatori');
        return;
    }
    
    btn.disabled = true;
    btn.textContent = 'Salvataggio...';
    msg.style.display = 'none';
    
    try {
        const resp = await fetch('/api/tv/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        
        if (data.success) {
            showTvMsg('success', '✅ Configurazione TV aggiornata: ' + config.ip + ' (' + config.mac + ')');
            // Ricarica stato con nuovo IP
            loadTVStatus();
        } else {
            showTvMsg('error', data.error);
        }
    } catch (e) {
        showTvMsg('error', 'Errore: ' + e.message);
    } finally {
        btn.disabled = false;
        btn.textContent = '💾 Applica IP/MAC';
    }
}

async function tvConnect() {
    const btn = document.getElementById('btnTvConnect');
    const msg = document.getElementById('tvMsg');
    const config = getTVConfig();
    
    btn.disabled = true;
    btn.textContent = 'Connessione... (accetta sulla TV)';
    msg.style.display = 'none';
    
    try {
        const resp = await fetch('/api/tv/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        
        if (data.success) {
            showTvMsg('success', data.message);
            tvConnected = true;
            setTvControlsEnabled(true);
            loadTVStatus();
        } else {
            showTvMsg('error', data.error);
        }
    } catch (e) {
        showTvMsg('error', 'Errore: ' + e.message);
    } finally {
        btn.disabled = false;
        btn.textContent = '🔗 Connetti WebOS';
    }
}
async function tvPowerOff() {
    const btn = document.getElementById('btnTvPowerOff');
    const msg = document.getElementById('tvMsg');
    const config = getTVConfig();
    btn.disabled = true; btn.textContent = 'Spegnimento...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/tv/power_off', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        if (data.success) {
            showTvMsg('success', data.message);
            tvConnected = false;
            setTvControlsEnabled(false);
        } else { showTvMsg('error', data.error); }
    } catch (e) { showTvMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = !tvConnected; btn.textContent = '📴 Spegni'; }
}

async function tvSetVolume(level) {
    if (!tvConnected) return;
    const config = getTVConfig();
    try {
        const resp = await fetch('/api/tv/volume', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...config, level: level }) });
        const data = await resp.json();
        if (!data.success) console.error('Volume error:', data.error);
    } catch (e) { console.error('Volume error:', e); }
}

async function tvMuteToggle() {
    if (!tvConnected) return;
    const muteOn = document.getElementById('tvMute').checked;
    const config = getTVConfig();
    try {
        const resp = await fetch('/api/tv/mute', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...config, mute: muteOn }) });
        const data = await resp.json();
        if (!data.success) { console.error('Mute error:', data.error); document.getElementById('tvMute').checked = !muteOn; }
    } catch (e) { console.error('Mute error:', e); document.getElementById('tvMute').checked = !muteOn; }
}

async function tvGetApps() {
    const btn = document.getElementById('btnTvApps');
    const listDiv = document.getElementById('tvAppsList');
    const msg = document.getElementById('tvMsg');
    const config = getTVConfig();
    btn.disabled = true; btn.textContent = 'Caricamento...'; msg.style.display = 'none'; listDiv.style.display = 'none';
    try {
        const resp = await fetch('/api/tv/apps', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        const data = await resp.json();
        if (data.success && data.apps) {
            listDiv.innerHTML = '<h4>App installate:</h4>';
            const ul = document.createElement('ul');
            ul.style.cssText = 'list-style: none; padding: 0;';
            data.apps.forEach(app => {
                const li = document.createElement('li');
                li.style.cssText = 'padding: 8px; border-bottom: 1px solid #eee; cursor: pointer;';
                li.addEventListener('click', () => tvLaunchApp(app.id));
                const title = document.createElement('strong');
                title.textContent = app.title || app.id;
                const small = document.createElement('small');
                small.style.color = '#888';
                small.textContent = ' (' + app.id + ')';
                li.append(title, small);
                ul.appendChild(li);
            });
            listDiv.appendChild(ul); listDiv.style.display = 'block';
            showTvMsg('success', data.apps.length + ' app trovate - Clicca per avviare');
        } else { showTvMsg('error', data.error || 'Nessuna app trovata'); }
    } catch (e) { showTvMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = !tvConnected; btn.textContent = '📱 Lista App'; }
}

async function tvLaunchApp(appId) {
    const msg = document.getElementById('tvMsg'); msg.style.display = 'none';
    const config = getTVConfig();
    try {
        const resp = await fetch('/api/tv/launch_app', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...config, app_id: appId }) });
        const data = await resp.json();
        if (data.success) showTvMsg('success', data.message); else showTvMsg('error', data.error);
    } catch (e) { showTvMsg('error', 'Errore: ' + e.message); }
}

// --- Canali ---

function tvPost(url, extra) {
    return fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...getTVConfig(), ...extra })
    }).then(r => r.json());
}

function showTvChannel(ch) {
    const el = document.getElementById('tvCurrentChannel');
    if (!ch || (ch.number == null && !ch.name)) { el.textContent = 'Canale: —'; return; }
    el.textContent = 'Canale: ' + (ch.number ?? '?') + (ch.name ? ' · ' + ch.name : '');
}

async function tvRefreshChannel() {
    try {
        const data = await tvPost('/api/tv/current_channel');
        if (data.success) showTvChannel(data.channel);
    } catch (e) { console.error('Errore lettura canale:', e); }
}

async function tvChangeChannel(params) {
    if (!tvConnected) return;
    document.getElementById('tvMsg').style.display = 'none';
    try {
        const data = await tvPost('/api/tv/channel', params);
        if (data.success) showTvChannel(data.channel); else showTvMsg('error', data.error);
    } catch (e) { showTvMsg('error', 'Errore: ' + e.message); }
}

function tvChannelStep(direction) {
    tvChangeChannel({ action: direction });
}

function tvGoToChannel() {
    const input = document.getElementById('tvChannelNumber');
    const number = input.value.trim();
    if (!/^\d{1,4}(-\d{1,3})?$/.test(number)) {
        showTvMsg('error', 'Inserisci un numero di canale valido (es. 5 o 501)');
        return;
    }
    tvChangeChannel({ number: number });
}

async function tvGetChannels() {
    const btn = document.getElementById('btnTvChannels');
    const listDiv = document.getElementById('tvChannelsList');
    btn.disabled = true; btn.textContent = 'Caricamento...';
    document.getElementById('tvMsg').style.display = 'none';
    listDiv.style.display = 'none';
    try {
        const data = await tvPost('/api/tv/channels');
        if (data.success) {
            listDiv.innerHTML = '<h4>Canali:</h4>';
            const ul = document.createElement('ul');
            ul.style.cssText = 'list-style: none; padding: 0;';
            data.channels.forEach(ch => {
                const li = document.createElement('li');
                li.style.cssText = 'padding: 6px 8px; border-bottom: 1px solid #eee; cursor: pointer;';
                li.addEventListener('click', () => tvChangeChannel({ channel_id: ch.id }));
                const num = document.createElement('strong');
                num.textContent = (ch.number ?? '') + ' ';
                li.append(num, document.createTextNode(ch.name || ch.id));
                ul.appendChild(li);
            });
            listDiv.appendChild(ul); listDiv.style.display = 'block';
            showTvMsg('success', data.channels.length + ' canali - Clicca per sintonizzare');
        } else { showTvMsg('error', data.error); }
    } catch (e) { showTvMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = !tvConnected; btn.textContent = '📋 Lista canali'; }
}

function showTvMsg(type, text) {
    const msg = document.getElementById('tvMsg');
    msg.className = 'status ' + type; msg.textContent = text; msg.style.display = 'block';
}

let volumeTimeout;
document.getElementById('tvVolume').addEventListener('input', function() {
    document.getElementById('tvVolumeLabel').value = this.value;
    clearTimeout(volumeTimeout);
    volumeTimeout = setTimeout(() => tvSetVolume(this.value), 300);
});

loadTVStatus();


// ============================================================
// Roborock Control Functions
// ============================================================

let roborockConnected = false;

function getRoborockConfig() {
    return {
        ip: document.getElementById('roborockIp').value.trim(),
        token: document.getElementById('roborockToken').value.trim()
    };
}

async function roborockSaveConfig() {
    const btn = document.getElementById('btnRbSaveConfig');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    if (!config.ip) { showRoborockMsg('error', 'IP obbligatorio'); return; }
    btn.disabled = true; btn.textContent = 'Salvataggio...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) {
            showRoborockMsg('success', data.message);
            setRoborockTokenSaved(data.has_token);
            if (hasRoborockToken()) roborockGetStatus();
        }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = '💾 Salva Config'; }
}

// Il token salvato resta sul server: qui sappiamo solo se esiste.
let roborockTokenSaved = false;

function setRoborockTokenSaved(saved) {
    roborockTokenSaved = !!saved;
    const field = document.getElementById('roborockToken');
    field.value = '';  // non lasciare il token in chiaro nella pagina
    field.placeholder = saved ? '✅ Token salvato (scrivine uno nuovo per sostituirlo)' : 'Token 32 caratteri hex';
    document.getElementById('btnRbForgetToken').style.display = saved ? '' : 'none';
    updateRoborockControls();
}

function hasRoborockToken() {
    const typed = document.getElementById('roborockToken').value.trim();
    return typed === '' ? roborockTokenSaved : /^[0-9a-fA-F]{32}$/.test(typed);
}

async function loadRoborockConfig() {
    try {
        const data = await (await fetch('/api/roborock/config')).json();
        if (data.ip) document.getElementById('roborockIp').value = data.ip;
        setRoborockTokenSaved(data.has_token);
        if (data.ip && data.has_token) roborockGetStatus();
    } catch (e) {
        console.error('Errore caricamento config Roborock:', e);
    }
}

async function roborockForgetToken() {
    const ip = document.getElementById('roborockIp').value.trim();
    try {
        const resp = await fetch('/api/roborock/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ip: ip, forget_token: true }) });
        const data = await resp.json();
        if (data.success) {
            roborockConnected = false;
            setRoborockTokenSaved(false);
            document.getElementById('roborockStatusDetail').style.display = 'none';
            showRoborockMsg('success', 'Token cancellato');
        } else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
}

function updateRoborockControls() {
    const enabled = hasRoborockToken() && roborockConnected;
    document.getElementById('btnRbStart').disabled = !enabled;
    document.getElementById('btnRbPause').disabled = !enabled;
    document.getElementById('btnRbStop').disabled = !enabled;
    document.getElementById('btnRbHome').disabled = !enabled;
    document.getElementById('btnRbFind').disabled = !enabled;
    // "Stato" serve anche a (ri)collegarsi: basta un token valido
    document.getElementById('btnRbStatus').disabled = !hasRoborockToken();
    document.getElementById('roborockMode').disabled = !enabled;
}

async function roborockGetStatus() {
    const btn = document.getElementById('btnRbStatus');
    const msg = document.getElementById('roborockMsg');
    const detailDiv = document.getElementById('roborockStatusDetail');
    const config = getRoborockConfig();
    btn.disabled = true; btn.textContent = 'Caricamento...'; msg.style.display = 'none'; detailDiv.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/status', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) { roborockConnected = true; updateRoborockControls(); detailDiv.style.display = 'block'; detailDiv.innerHTML = '<strong>Stato Roborock:</strong>'; const pre = document.createElement('pre'); pre.textContent = JSON.stringify(data.status, null, 2); detailDiv.appendChild(pre); showRoborockMsg('success', 'Stato aggiornato'); }
        else { roborockConnected = false; updateRoborockControls(); showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = !hasRoborockToken(); btn.textContent = '📊 Stato'; }
}

async function roborockStartClean() {
    const btn = document.getElementById('btnRbStart');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    const mode = parseInt(document.getElementById('roborockMode').value);
    btn.disabled = true; btn.textContent = 'Avvio...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/start_clean', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...config, mode: mode }) });
        const data = await resp.json();
        if (data.success) { showRoborockMsg('success', data.message); setTimeout(roborockGetStatus, 2000); }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = 'Avvia Pulizia'; }
}

async function roborockStopClean() {
    const btn = document.getElementById('btnRbStop');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    btn.disabled = true; btn.textContent = 'Stop...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/stop_clean', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) { showRoborockMsg('success', data.message); setTimeout(roborockGetStatus, 2000); }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = 'Stop'; }
}

async function roborockPauseClean() {
    const btn = document.getElementById('btnRbPause');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    btn.disabled = true; btn.textContent = 'Pausa...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/pause_clean', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) { showRoborockMsg('success', data.message); setTimeout(roborockGetStatus, 2000); }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = 'Pausa'; }
}

async function roborockHome() {
    const btn = document.getElementById('btnRbHome');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    btn.disabled = true; btn.textContent = 'Ritorno...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/home', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) { showRoborockMsg('success', data.message); setTimeout(roborockGetStatus, 2000); }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = 'Torna Base'; }
}

async function roborockFindMe() {
    const btn = document.getElementById('btnRbFind');
    const msg = document.getElementById('roborockMsg');
    const config = getRoborockConfig();
    btn.disabled = true; btn.textContent = 'Suono...'; msg.style.display = 'none';
    try {
        const resp = await fetch('/api/roborock/find_me', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
        const data = await resp.json();
        if (data.success) { showRoborockMsg('success', data.message); }
        else { showRoborockMsg('error', data.error); }
    } catch (e) { showRoborockMsg('error', 'Errore: ' + e.message); }
    finally { btn.disabled = false; btn.textContent = 'Trova Robot'; }
}

function showRoborockMsg(type, text) {
    const msg = document.getElementById('roborockMsg');
    msg.className = 'status ' + type; msg.textContent = text; msg.style.display = 'block';
}

document.getElementById('roborockToken').addEventListener('input', updateRoborockControls);

loadRoborockConfig();

function checkRoborockInResults(devices) {
    const panel = document.getElementById('roborockControlPanel');
    const statusDiv = document.getElementById('roborockStatus');
    const rbDevices = devices.filter(d => d.is_roborock);
    if (rbDevices.length > 0) {
        panel.style.display = 'block';
        statusDiv.style.display = 'block';
        const ips = rbDevices.map(d => d.ip + ' (' + d.device_type + ')').join(', ');
        statusDiv.innerHTML = '<strong>Roborock rilevato:</strong> ';
        statusDiv.append(ips);
        if (rbDevices.length === 1) { document.getElementById('roborockIp').value = rbDevices[0].ip; }
    }
}
