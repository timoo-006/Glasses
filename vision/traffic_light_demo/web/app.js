// Webapp fuer Ampel- und Texterkennung.
// Der Laptop rechnet; diese Seite zeigt den Zustand und spricht die Ansagen.
// Regeln:
// - Ampel: Ansage bei jedem Wechsel (Rot, Gruen, Gelb). "Keine Ampel" erst
//   nach 3 s ohne Ampel. Solange Gruen gilt, alle 1,5 s ein kurzer Ton.
// - Die Ampel unterbricht das Vorlesen von Text. Der Text wird danach nicht
//   fortgesetzt, nur ueber "Wiederholen".
// - Jedes Geraet hat einen eigenen Ton-Schalter; alle sehen denselben Zustand.
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);

  const WORDS = { ROT: "Rot", GRUEN: "Grün", GELB: "Gelb" };
  const DISPLAY = { ROT: "ROT", GRUEN: "GRÜN", GELB: "GELB" };
  const UNKNOWN_ANNOUNCE_MS = 3000;
  const CAMERA_ANNOUNCE_MS = 2000;
  const DISCONNECT_ANNOUNCE_MS = 2000;
  const DISCONNECT_WARNING_MS = 5000;
  const GREEN_TONE_MS = 1500;
  const STALE_MS = 3000;
  const RESTART_SPEECH_MS = 120;
  const SLEEP_CONFIRM_MS = 4000;

  let devView = location.pathname.startsWith("/entwickler");
  let socket = null;
  let freshConnection = false;
  let connected = false;
  let everConnected = false;
  let lastMessageAt = 0;
  let disconnectedSince = Date.now();
  let disconnectAnnounced = false;
  let lastDisconnectWarning = 0;
  let state = null;

  let soundOn = false;
  let audio = null;
  let voice = null;
  let speechGeneration = 0;
  let textUtterances = 0;
  let wakeLock = null;

  let announced = null; // zuletzt angesagt: ROT, GRUEN, GELB oder KEINE
  let unknownSince = null;
  let cameraOk = null;
  let cameraChangedAt = 0;
  let cameraAnnounced = null;
  let lastControls = null;
  let batteryLow = null; // zuletzt gesehener Zustand "Akku schwach"
  let speechId = null;
  let stopId = null;
  let sleepConfirmUntil = 0; // erster Tipp auf "Brille schlafen" bis zu diesem Zeitpunkt
  let sleepStatus = null; // zuletzt gesehene Rueckmeldung zum Schlafen

  // ---------- Sprache und Ton ----------

  const canSpeak = "speechSynthesis" in window;

  function pickVoice() {
    if (!canSpeak) return;
    const german = speechSynthesis.getVoices().filter(
      (v) => (v.lang || "").toLowerCase().startsWith("de"));
    voice = german.find((v) => v.localService) || german[0] || null;
  }
  if (canSpeak) {
    pickVoice();
    speechSynthesis.addEventListener("voiceschanged", pickVoice);
  }

  function cancelSpeech() {
    speechGeneration += 1;
    textUtterances = 0;
    speechSynthesis.cancel();
  }

  function enqueue(text, isText) {
    const generation = speechGeneration;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "de-DE";
    if (voice) utterance.voice = voice;
    if (isText) {
      textUtterances += 1;
      utterance.onend = utterance.onerror = () => {
        if (generation === speechGeneration) textUtterances = Math.max(0, textUtterances - 1);
      };
    }
    speechSynthesis.speak(utterance);
  }

  // Manche Browser verschlucken speak() direkt nach cancel(); kurz warten.
  function afterCancel(cancelled, action) {
    if (cancelled) setTimeout(action, RESTART_SPEECH_MS);
    else action();
  }

  // Ampel und Hinweise: unterbrechen laufendes Vorlesen, aber nicht einander.
  function say(text) {
    if (!soundOn || !canSpeak) return;
    const cancelled = textUtterances > 0;
    if (cancelled) cancelSpeech();
    afterCancel(cancelled, () => enqueue(text, false));
  }

  // Langer Text in Stuecken; einige Browser brechen sehr lange Ansagen ab.
  function chunks(text) {
    const parts = [];
    for (const line of text.split(/\n+/)) {
      for (const sentence of line.match(/[^.!?]+[.!?]*\s*/g) || []) {
        let rest = sentence.trim();
        while (rest.length > 180) {
          let cut = rest.lastIndexOf(" ", 180);
          if (cut < 60) cut = 180;
          parts.push(rest.slice(0, cut));
          rest = rest.slice(cut).trim();
        }
        if (rest) parts.push(rest);
      }
    }
    return parts;
  }

  function sayText(text) {
    if (!soundOn || !canSpeak || !text || !text.trim()) return;
    const cancelled = textUtterances > 0;
    if (cancelled) cancelSpeech();
    afterCancel(cancelled, () => chunks(text).forEach((part) => enqueue(part, true)));
  }

  function stopText() {
    if (canSpeak && textUtterances > 0) cancelSpeech();
  }

  function beep(frequency, milliseconds) {
    if (!soundOn || !audio || audio.state !== "running") return;
    const start = audio.currentTime;
    const end = start + milliseconds / 1000;
    const oscillator = audio.createOscillator();
    const gain = audio.createGain();
    oscillator.type = "sine";
    oscillator.frequency.value = frequency;
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(0.35, start + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, end);
    oscillator.connect(gain).connect(audio.destination);
    oscillator.start(start);
    oscillator.stop(end + 0.02);
  }

  // Muss direkt aus einem Tipp aufgerufen werden, sonst bleiben Browser stumm.
  function unlockAudio() {
    try {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!audio && Context) audio = new Context();
      if (audio && audio.state === "suspended") audio.resume();
    } catch (error) {
      audio = null;
    }
  }

  function enableSound() {
    soundOn = true;
    unlockAudio();
    if (canSpeak) {
      pickVoice();
      cancelSpeech();
      enqueue("Ton an", false);
    }
    announced = null; // aktuelle Ampelfarbe gleich noch einmal ansagen
    requestWakeLock();
    render();
  }

  function disableSound() {
    if (canSpeak) cancelSpeech();
    soundOn = false;
    render();
  }

  async function requestWakeLock() {
    if (!("wakeLock" in navigator)) {
      $("lock-hint").hidden = false;
      return;
    }
    try {
      wakeLock = await navigator.wakeLock.request("screen");
      $("lock-hint").hidden = true;
    } catch (error) {
      $("lock-hint").hidden = false;
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && soundOn && !devView) requestWakeLock();
  });

  // ---------- Verbindung ----------

  function connect() {
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${protocol}//${location.host}/ws`);
    socket = ws;
    ws.onopen = () => { freshConnection = true; };
    ws.onmessage = (event) => {
      if (ws !== socket) return;
      lastMessageAt = Date.now();
      let message;
      try { message = JSON.parse(event.data); } catch (error) { return; }
      if (message.type === "state") onState(message);
    };
    ws.onclose = () => {
      if (ws !== socket) return;
      socket = null;
      setConnected(false);
      setTimeout(connect, 1000);
    };
    ws.onerror = () => ws.close();
  }

  function send(cmd, value) {
    if (!socket || socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(value === undefined ? { cmd } : { cmd, value }));
    return true;
  }

  function setConnected(value) {
    if (value === connected) return;
    connected = value;
    if (value) {
      if (disconnectAnnounced) say("Verbindung wieder da");
      everConnected = true;
      disconnectAnnounced = false;
      disconnectedSince = null;
    } else {
      disconnectedSince = Date.now();
      unknownSince = null;
    }
    render();
  }

  // Ueberwacht Verbindung, Ansagen ohne neue Nachricht und den Gruen-Ton.
  setInterval(() => {
    const now = Date.now();
    if (connected && now - lastMessageAt > STALE_MS && socket) socket.close();
    if (!connected && everConnected && disconnectedSince !== null) {
      if (!disconnectAnnounced && now - disconnectedSince >= DISCONNECT_ANNOUNCE_MS) {
        disconnectAnnounced = true;
        lastDisconnectWarning = now;
        if (announced !== null) announced = "KEINE";
        say("Verbindung zum Laptop unterbrochen");
      } else if (disconnectAnnounced && now - lastDisconnectWarning >= DISCONNECT_WARNING_MS) {
        lastDisconnectWarning = now;
        beep(330, 180);
        setTimeout(() => beep(330, 180), 260);
      }
    }
  }, 250);

  setInterval(() => {
    if (connected && state && ampelKey(state) === "GRUEN" && announced === "GRUEN") beep(880, 110);
  }, GREEN_TONE_MS);

  // ---------- Zustand vom Laptop ----------

  function ampelKey(current) {
    const controls = current.controls;
    if (!controls) return "WARTEN";
    if (!controls.enabled) return "PAUSE";
    if (!current.camera_ok) return "KAMERA";
    return current.ampel.stable; // ROT, GRUEN, GELB oder UNBEKANNT
  }

  function onState(next) {
    const first = freshConnection;
    freshConnection = false;
    state = next;
    setConnected(true);
    handleText(next.text, first);
    handleControls(next, first);
    handleCamera(next, first);
    handleBattery(next, first);
    handleSleep(next, first);
    handleAmpel(next);
    render();
  }

  // Rueckmeldung der Brille zum Schlafen einmal ansagen.
  function handleSleep(next, first) {
    const status = next.sleep ? next.sleep.status : "";
    if (!first && sleepStatus !== null && status && status !== sleepStatus) say(status);
    sleepStatus = status;
  }

  // Einmal ansagen, wenn der Akku der Brille schwach wird.
  function handleBattery(next, first) {
    const low = Boolean(next.battery && next.battery.low);
    if (first || batteryLow === null) {
      batteryLow = low;
      return;
    }
    if (low && !batteryLow) say("Akku der Brille schwach");
    batteryLow = low;
  }

  function handleText(text, first) {
    if (!text || !text.available) return;
    // Nach dem (Wieder-)Verbinden keinen alten Text vorlesen.
    if (first || speechId === null) {
      speechId = text.speech_id;
      stopId = text.stop_id;
      return;
    }
    if (text.stop_id !== stopId) {
      stopId = text.stop_id;
      stopText();
    }
    if (text.speech_id !== speechId) {
      speechId = text.speech_id;
      sayText(text.speech_text);
    }
  }

  function handleControls(next, first) {
    const controls = next.controls;
    const key = controls ? `${controls.mode}/${controls.enabled}` : "none";
    if (first || lastControls === null) {
      lastControls = key;
      return;
    }
    if (key === lastControls) return;
    const [previousMode, previousEnabled] = lastControls.split("/");
    lastControls = key;
    if (!controls) return;
    if (String(controls.enabled) !== previousEnabled && previousEnabled !== undefined) {
      say(controls.enabled ? "Erkennung läuft" : "Erkennung pausiert");
    }
    if (controls.mode !== previousMode && previousMode !== "none" && next.modes_available) {
      say(controls.mode === "drive" ? "Modus Drive" : "Modus Walk");
    }
  }

  function handleCamera(next, first) {
    const ok = Boolean(next.camera_ok);
    const now = Date.now();
    if (first || cameraOk === null) {
      cameraOk = ok;
      cameraAnnounced = ok;
      cameraChangedAt = now;
      return;
    }
    if (ok !== cameraOk) {
      cameraOk = ok;
      cameraChangedAt = now;
    }
    if (ok !== cameraAnnounced && now - cameraChangedAt >= CAMERA_ANNOUNCE_MS) {
      cameraAnnounced = ok;
      say(ok ? "Kamera verbunden" : "Kein Kamerabild");
    }
  }

  function handleAmpel(next) {
    const key = ampelKey(next);
    if (key in WORDS) {
      unknownSince = null;
      if (announced !== key) {
        announced = key;
        say(WORDS[key]);
      }
      return;
    }
    if (key !== "UNBEKANNT") {
      // Pause, Kamera oder Brille fehlt: dafuer gibt es eigene Ansagen.
      unknownSince = null;
      if (announced !== null) announced = "KEINE";
      return;
    }
    const now = Date.now();
    if (unknownSince === null) unknownSince = now;
    if (announced !== null && announced !== "KEINE" && now - unknownSince >= UNKNOWN_ANNOUNCE_MS) {
      announced = "KEINE";
      say("Keine Ampel");
    }
  }

  // ---------- Anzeige ----------

  function setPressed(button, pressed) {
    button.setAttribute("aria-pressed", pressed ? "true" : "false");
  }

  function render() {
    document.body.classList.toggle("dev", devView);
    $("dev").hidden = !devView;
    $("view").textContent = devView ? "Hauptansicht" : "Entwickler";
    $("sound").textContent = soundOn ? "Ton an" : "Ton aus";
    setPressed($("sound"), soundOn);

    const connection = $("connection");
    connection.textContent = connected ? "Verbunden" : (everConnected ? "Keine Verbindung" : "Verbinde");
    connection.classList.toggle("ok", connected);

    renderBattery();
    renderAmpel();
    renderText();
    renderModes();
    renderSleep();
    renderDev();
  }

  function renderBattery() {
    const element = $("battery");
    const battery = connected && state ? state.battery : null;
    element.hidden = !battery;
    if (!battery) return;
    const percent = Math.round(battery.percent);
    element.classList.toggle("low", Boolean(battery.low));
    const icon = document.createElement("span");
    icon.className = "batt-icon";
    icon.setAttribute("aria-hidden", "true");
    const fill = document.createElement("span");
    fill.className = "batt-fill";
    fill.style.width = `calc(${percent}% - 2px)`;
    icon.append(fill);
    element.replaceChildren(icon, document.createTextNode(`${percent} %`));
    element.setAttribute("aria-label", `Akku der Brille ${percent} Prozent${battery.low ? ", schwach" : ""}`);
  }

  function renderAmpel() {
    let tone = "offline";
    let word = everConnected ? "Keine Verbindung" : "Verbinde …";
    let detail = "";
    let pict = "none";
    let progress = 0;
    let mode = "–";
    if (connected && state) {
      const key = ampelKey(state);
      const controls = state.controls;
      const drive = Boolean(controls) && controls.mode === "drive";
      const { stable, candidate } = state.ampel;
      if (controls) mode = controls.enabled ? (drive ? "Drive" : "Walk") : "Pause";
      tone = "unknown";
      if (key in DISPLAY) {
        tone = key.toLowerCase();
        word = DISPLAY[key];
        pict = key === "GELB" || drive ? "lamp" : (key === "ROT" ? "stand" : "walk");
      } else if (key === "PAUSE") {
        tone = "pause";
        word = "Pausiert";
        pict = "pause";
      } else if (key === "KAMERA") {
        word = "Kein Kamerabild";
      } else if (key === "WARTEN") {
        word = "Warte auf Brille";
      } else {
        word = "Keine Ampel";
      }
      if ((key in DISPLAY || key === "UNBEKANNT") && candidate !== stable) {
        detail = candidate in WORDS ? `Prüfe ${WORDS[candidate]} …` : "Signal verloren …";
        progress = state.ampel.progress;
      }
      if (state.conflict) detail = "Widerspruch zwischen den Modellen";
    }
    const ampel = $("ampel");
    ampel.className = `signal is-${tone}`;
    $("pict").setAttribute("data-pict", pict);
    $("signal-mode").textContent = mode;
    $("ampel-word").textContent = word;
    $("ampel-detail").textContent = detail;
    $("meter-fill").style.width = `${Math.round(progress * 100)}%`;
    ampel.setAttribute("aria-label", `Ampel: ${word}${detail ? ". " + detail : ""}`);
  }

  function textInfo() {
    const text = state && state.text;
    if (!connected || !text) return { label: "Text lesen", ok: false };
    if (!text.available) return { label: "Texterkennung aus", ok: false };
    if (text.busy && !text.ready) return { label: "Texterkennung lädt …", ok: false };
    if (text.busy) return { label: "Erkenne Text …", ok: false };
    if (!text.ready) return { label: "Texterkennung nicht verfügbar", ok: false };
    return { label: "Text lesen", ok: true };
  }

  function renderText() {
    const info = textInfo();
    const read = $("read");
    const text = state && state.text;
    $("read-label").textContent = info.label;
    read.setAttribute("aria-disabled", info.ok ? "false" : "true");
    read.classList.toggle("is-busy", Boolean(connected && text && text.busy));
    const hasLines = Boolean(text && text.lines && text.lines.length);
    $("repeat").disabled = !connected || !hasLines;
    $("stop").disabled = !connected || !(text && text.available);
    const box = $("text");
    box.classList.toggle("empty", !hasLines);
    box.textContent = hasLines ? text.lines.join("\n") : "Noch nichts gelesen.";
  }

  function renderModes() {
    const controls = state && state.controls;
    const usable = connected && Boolean(controls);
    const modes = Boolean(state && state.modes_available);
    $("walk").disabled = !usable || !modes;
    $("drive").disabled = !usable || !modes;
    $("pause").disabled = !usable;
    setPressed($("walk"), Boolean(controls) && controls.mode === "walk");
    setPressed($("drive"), Boolean(controls) && controls.mode === "drive");
    setPressed($("pause"), Boolean(controls) && !controls.enabled);
    $("pause").textContent = controls && !controls.enabled ? "Weiter" : "Pause";
    $("mode-hint").hidden = !connected || !state || modes;
  }

  function renderSleep() {
    const sleep = connected && state ? state.sleep : null;
    $("sleep-row").hidden = !sleep;
    const confirming = Date.now() < sleepConfirmUntil;
    $("sleep").textContent = confirming ? "Nochmal tippen: schlafen" : "Brille schlafen";
    const status = sleep ? sleep.status : "";
    $("sleep-status").hidden = !status;
    $("sleep-status").textContent = status;
  }

  function stat(name, value) {
    const dt = document.createElement("dt");
    dt.textContent = name;
    const dd = document.createElement("dd");
    dd.textContent = value;
    return [dt, dd];
  }

  function renderDev() {
    const video = $("video");
    if (devView && connected) {
      if (!video.getAttribute("src")) video.src = `/video.mjpg?t=${Date.now()}`;
    } else if (video.getAttribute("src")) {
      video.removeAttribute("src"); // beendet den Videostream
    }
    if (!devView) return;
    $("dev-fps").textContent = connected && state && state.analysis_fps !== null
      ? `${state.analysis_fps.toFixed(1)} B/s` : "";
    const items = [];
    if (state) {
      const a = state.ampel;
      const controls = state.controls;
      items.push(
        stat("Status", state.status),
        stat("Ampel", `${a.stable} (Kandidat ${a.candidate}, ${Math.round(a.progress * 100)} %)`),
        stat("Bildalter", state.frame_age === null ? "–" : `${state.frame_age.toFixed(2)} s`),
        stat("Auswertung", state.analysis_fps === null ? "–" : `${state.analysis_fps.toFixed(1)} Bilder/s`),
        stat("Kamera", state.camera_ok ? "verbunden" : "kein aktuelles Bild"),
        stat("Akku", state.battery
          ? `${state.battery.percent} % (${(state.battery.mv / 1000).toFixed(2)} V)${state.battery.low ? ", schwach" : ""}`
          : "kein Wert"),
        stat("Modus", controls ? `${controls.mode}${controls.enabled ? "" : " / Pause"}` : "warte auf Brille"),
        stat("Walk/Drive", state.modes_available ? "verfügbar" : "nur Fußgängermodell"),
        stat("Touchpads", !state.touch ? "aus" : (state.touch_connected ? "verbunden" : "kein Status")),
        stat("Konflikt", state.conflict ? "ja" : "nein"),
        stat("Text", state.text.available ? state.text.status : "aus"),
      );
      $("url").textContent = state.url;
    }
    $("stats").replaceChildren(...items.flat());
  }

  // ---------- Bedienung ----------

  function onTap(id, action) {
    $(id).addEventListener("click", () => {
      if (soundOn) unlockAudio();
      action();
    });
  }

  $("start-button").addEventListener("click", () => {
    $("start").hidden = true;
    enableSound();
  });

  onTap("sound", () => (soundOn ? disableSound() : enableSound()));

  onTap("view", () => {
    devView = !devView;
    history.replaceState(null, "", devView ? "/entwickler" : "/");
    render();
  });

  onTap("read", () => {
    const text = state && state.text;
    if (!connected) return say("Keine Verbindung zum Laptop");
    if (!text || !text.available) return say("Texterkennung ist aus");
    if (text.busy && !text.ready) return say("Texterkennung lädt noch");
    if (text.busy) return say("Erkenne bereits Text");
    if (!text.ready) return say("Texterkennung nicht verfügbar");
    stopText();
    if (send("text_read")) say("Bitte ruhig halten");
  });

  onTap("repeat", () => send("text_repeat"));

  onTap("stop", () => {
    stopText();
    send("text_stop");
  });

  onTap("walk", () => send("mode", "walk"));
  onTap("drive", () => send("mode", "drive"));
  onTap("pause", () => {
    const controls = state && state.controls;
    if (controls) send("pause", controls.enabled);
  });

  // Zwei Tipps, damit die Brille nicht aus Versehen unterwegs einschlaeft.
  onTap("sleep", () => {
    if (!connected) return say("Keine Verbindung zum Laptop");
    if (Date.now() < sleepConfirmUntil) {
      sleepConfirmUntil = 0;
      send("glasses_sleep");
    } else {
      sleepConfirmUntil = Date.now() + SLEEP_CONFIRM_MS;
      say("Nochmal tippen, um die Brille schlafen zu legen");
      setTimeout(render, SLEEP_CONFIRM_MS + 50);
    }
    render();
  });

  // Hauptansicht startet mit dem Start-Knopf (Ton an), Entwickleransicht ohne Ton.
  $("start").hidden = devView;
  render();
  connect();
})();
