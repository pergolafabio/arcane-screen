// The panel, card and floating receiver share one WebRTC session per tab.
class ArcaneIntercom extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"}).innerHTML = `
      <style>
        :host{display:block}
        :host([floating]){position:fixed;inset:auto 16px max(16px,env(safe-area-inset-bottom)) auto;
          width:min(390px,calc(100vw - 32px));z-index:10000}
        :host([floating]) ha-card{box-shadow:0 6px 32px #0004;background:var(--card-background-color,#fff);
          color:var(--primary-text-color,#202124);border-radius:16px}
        :host([floating]) section,:host([floating]) #tools{display:none}
        :host([hidden]){display:none}
        ha-card{display:block;padding:18px;background:var(--card-background-color,#fff);
          color:var(--primary-text-color,#202124);border-radius:var(--ha-card-border-radius,12px)}
        header,.row,footer{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
        header{font-size:20px;margin-bottom:12px}
        small,output{color:var(--secondary-text-color);font-size:14px}
        .row{padding:9px 0;border-top:1px solid var(--divider-color)}
        label{flex:1;overflow-wrap:anywhere;cursor:pointer}
        input{accent-color:var(--primary-color);margin-right:10px}
        button,select{font:inherit;background:var(--secondary-background-color);color:inherit;
          border:0;border-radius:20px;padding:8px 14px;cursor:pointer}
        button:disabled{opacity:.45}
        .primary{background:var(--primary-color);color:var(--text-primary-color,white)}
        .end{color:var(--error-color)}
        footer,output,audio{margin-top:12px}output{display:block}audio{width:100%}
        [hidden]{display:none}
      </style>
      <ha-card>
        <header>Arcane Intercom <small></small></header>
        <section></section>
        <footer id="tools">
          <button id="record" class="primary">Record</button>
          <select aria-label="Plays"><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option></select> plays
          <button id="send" disabled>Send</button>
        </footer>
        <footer id="phone" hidden><strong></strong><button id="answer" class="primary">Answer</button>
          <button id="end" class="end">Decline</button></footer>
        <output aria-live="polite">Connecting…</output>
        <audio controls hidden playsinline></audio>
      </ha-card>`;
    this.$ = selector => this.shadowRoot.querySelector(selector);
    this.tab = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
    this.queue = [];
    this.$("#record").onclick = () => this.record();
    this.$("#send").onclick = () => this.send();
    this.$("#answer").onclick = () => this.connect(this.incoming);
    this.$("#end").onclick = () => this.end();
    this.$("audio").onended = () => this.playNext();
    this.$("audio").onerror = () => {
      if (this.playing) this.playNext();
    };
  }

  connectedCallback() {
    if (this.timer) return;
    this.refresh();
    this.timer = setInterval(() => this.refresh(), 2500);
  }
  disconnectedCallback() {
    // Moving the controls between dashboard, panel and popup keeps media alive.
    queueMicrotask(() => {
      if (!this.isConnected) this.stop();
    });
  }
  stop() {
    clearInterval(this.timer);
    this.timer = null;
    if (this.active) this.end();
    if (this.recorder?.state === "recording") this.recorder.stop();
    this.queue = [];
    this.incoming = this.clip = null;
    this.context?.close();
    this.context = null;
    this.playing = false;
    this.$("audio").pause();
    this.$("audio").hidden = true;
    this.$("section").replaceChildren();
    this.$("small").textContent = "";
    this.key = null;
    this.offline = true;
  }
  status(text) {
    this.$("output").textContent = text;
    positionControls();
  }

  async api(path, body, headers = {}, method = "POST") {
    const response = await this.ha.fetchWithAuth("/api/arcane_screen/" + path, {
      method, body, headers: {...headers, "X-Arcane-Tab": this.tab}, cache: "no-store"
    });
    if (response.status === 403 && path === "intercom/status") this.deniedUntil = Date.now() + 60000;
    if (!response.ok) throw Error(response.status === 403 ? "Local access and intercom permission required."
      : response.status === 409 ? "Busy or already answered." : "Recipient or session unavailable.");
    return response.json();
  }

  async refresh() {
    if (!this.ha || this.loading || (this.background && this.deniedUntil > Date.now())) return;
    this.loading = true;
    try {
      const data = await this.api("intercom/status", undefined, {
        "X-Arcane-Background": this.background ? "1" : "0"
      });
      this.deniedUntil = 0;
      if (!this.isConnected) return;
      this.$("small").textContent = data.name;
      const receiveOnly = !data.targets.length;
      if (this.offline !== false || this.receiveOnly !== receiveOnly) {
        this.status(receiveOnly ? "Ready to receive calls and broadcasts." : "Select recipients to broadcast, or tap Call.");
      }
      this.receiveOnly = receiveOnly;
      this.offline = false;
      const key = JSON.stringify(data.targets);
      if (key !== this.key) {
        this.key = key;
        const checked = this.selected();
        this.$("section").replaceChildren(...data.targets.map(target => {
          const row = document.createElement("div");
          row.className = "row";
          row.innerHTML = '<label><input type="checkbox"></label><button>Call</button>';
          const input = row.querySelector("input");
          input.value = target.id;
          input.checked = checked.includes(target.id);
          row.querySelector("label").append(target.name);
          row.querySelector("button").onclick = () => this.connect(null, target);
          return row;
        }));
      }
      this.queue.push(...data.clips);
      if (!this.active && !this.busy) {
        if (this.incoming && !data.incoming) this.status("Call no longer ringing.");
        this.incoming = data.incoming;
        this.ui();
        if (this.incoming) this.ring();
        else if (!this.playing) this.playNext();
      }
    } catch (error) {
      this.incoming = null;
      this.key = null;
      this.$("section").replaceChildren();
      this.ui();
      this.offline = true;
      this.status(error.message);
    } finally { this.loading = false; positionControls(); }
  }

  ui() {
    const call = this.active || this.incoming;
    this.$("#phone").hidden = !call;
    this.$("#tools").hidden = !!call || (this.receiveOnly && !this.busy);
    this.$("section").hidden = !!call;
    this.$("strong").textContent = call?.target || "";
    this.$("#answer").hidden = !!this.active;
    this.$("#end").textContent = this.active ? "Hang up" : "Decline";
    this.$("#send").disabled = !this.clip || this.busy;
    this.$("#record").disabled = this.busy && this.recorder?.state !== "recording";
    this.shadowRoot.querySelectorAll(".row button").forEach(button => button.disabled = !!this.busy);
  }

  ring() {
    this.status("Incoming call");
    if (!window.AudioContext) return;
    this.context ||= new AudioContext();
    const tone = this.context.createOscillator(), gain = this.context.createGain();
    gain.gain.value = 0.08;
    tone.connect(gain).connect(this.context.destination);
    tone.start();
    tone.stop(this.context.currentTime + 0.35);
  }

  selected() {
    return Array.from(this.shadowRoot.querySelectorAll("input:checked"), node => node.value);
  }
  async mic() {
    if (!navigator.mediaDevices?.getUserMedia) throw Error("Open Home Assistant over HTTPS to use the microphone.");
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    if (this.isConnected) return stream;
    stream.getTracks().forEach(track => track.stop());
    throw Error("Card closed.");
  }
  async record() {
    if (this.recorder?.state === "recording") return this.recorder.stop();
    if (!this.selected().length) return this.status("Select recipients first.");
    this.busy = true;
    this.ui();
    let stream;
    try {
      stream = await this.mic();
      this.clip = null;
      const recorder = this.recorder = new MediaRecorder(stream);
      const start = Date.now();
      recorder.ondataavailable = event => {
        this.clip = event.data;
        this.seconds = Math.min(60, Math.max(1, Math.ceil((Date.now() - start) / 1000)));
      };
      recorder.onstop = () => {
        clearTimeout(timeout);
        stream.getTracks().forEach(track => track.stop());
        this.busy = false;
        this.$("#record").textContent = "Record";
        this.status("Recording ready. Press Send to broadcast.");
        this.ui();
      };
      recorder.start();
      const timeout = setTimeout(() => recorder.stop(), 60000);
      this.$("#record").textContent = "Stop";
      this.status("Recording… Up to 60 seconds.");
      this.ui();
    } catch (error) {
      stream?.getTracks().forEach(track => track.stop());
      this.busy = false;
      this.status(error.message);
      this.ui();
    }
  }
  async send() {
    if (!this.selected().length) return this.status("Select recipients first.");
    this.busy = true;
    this.ui();
    this.status("Sending…");
    try {
      const result = await this.api("intercom/broadcast", this.clip, {
        "X-Arcane-Targets": JSON.stringify(this.selected()),
        "X-Arcane-Repeats": this.$("select").value,
        "X-Arcane-Duration": String(this.seconds)
      });
      this.status(`Sent to ${result.delivered} of ${result.total}.`);
    } catch (error) { this.status(error.message); }
    finally { this.busy = false; this.ui(); }
  }
  playNext() {
    const audio = this.$("audio");
    this.playing = false;
    if (this.active || this.busy || !this.queue.length) {
      if (!this.active) audio.hidden = true;
      positionControls();
      return;
    }
    const clip = this.queue[0];
    if (--clip.repeats <= 0) this.queue.shift();
    this.playing = true;
    this.status("Broadcast from " + clip.name);
    audio.hidden = false;
    audio.src = clip.url;
    audio.play().catch(() => this.status("Press play for " + clip.name));
  }

  signal(call, type, data) {
    const path = "intercom-session/" + call.call + "/" + call.token;
    if (!type) return this.api(path + "?role=" + call.role, undefined, {}, "GET");
    return this.api(path, JSON.stringify({role:call.role, type, data}), {"Content-Type":"application/json"});
  }
  async connect(incoming, target) {
    if (this.active || this.busy) return;
    const call = this.active = incoming ? {...incoming, role:"callee"} : {...target, role:"caller", target:target.name};
    this.incoming = null;
    this.ui();
    const audio = this.$("audio");
    audio.pause();
    audio.removeAttribute("src");
    this.playing = false;
    this.status("Opening microphone…");
    try {
      const stream = await this.mic();
      if (this.active !== call) return stream.getTracks().forEach(track => track.stop());
      call.stream = stream;
      const pc = call.pc = new RTCPeerConnection({iceServers:[]});
      stream.getTracks().forEach(track => pc.addTrack(track, stream));
      pc.ontrack = event => {
        if (this.active !== call) return;
        audio.srcObject = event.streams[0];
        audio.hidden = false;
        audio.play().catch(() => this.status("Press play to hear the call."));
      };
      pc.onconnectionstatechange = () => {
        if (this.active !== call) return;
        if (pc.connectionState === "connected") this.status("Call in progress");
        if (pc.connectionState === "failed") this.end("Could not connect.");
      };
      if (incoming) {
        await this.signal(call, "accept");
        call.accepted = true;
        this.status("Connecting…");
      } else {
        this.status("Connecting…");
        const offer = await this.description(pc, await pc.createOffer());
        if (this.active !== call) return;
        Object.assign(call, await this.api("intercom/call", JSON.stringify({target:target.id}), {"Content-Type":"application/json"}));
        if (this.active !== call) return await this.signal(call, "hangup");
        await this.signal(call, "offer", offer);
        this.status("Ringing…");
      }
      while (this.active === call) {
        const state = await this.signal(call);
        if (this.active !== call) return;
        if (!["ringing","accepted"].includes(state.state)) return this.end("Call " + state.state, false);
        const message = state.messages[0];
        if (message && !pc.remoteDescription) {
          await pc.setRemoteDescription(message.data);
          if (incoming) {
            const answer = await this.description(pc, await pc.createAnswer());
            if (this.active === call) await this.signal(call, "answer", answer);
          }
        }
        await new Promise(resolve => setTimeout(resolve, 600));
      }
    } catch (error) {
      if (this.active === call) this.end(error.message, !incoming || call.accepted);
    }
  }
  async description(pc, description) {
    await pc.setLocalDescription(description);
    if (pc.iceGatheringState !== "complete") {
      await new Promise(resolve => {
        const timeout = setTimeout(resolve, 7000);
        pc.onicegatheringstatechange = () => {
          if (pc.iceGatheringState === "complete") { clearTimeout(timeout); resolve(); }
        };
      });
    }
    return pc.localDescription.toJSON();
  }
  end(message = "Call ended", notify = true) {
    const call = this.active || {...this.incoming, role:"callee"};
    if (notify && call.call) this.signal(call, this.active ? "hangup" : "decline").catch(() => {});
    this.active = this.incoming = null;
    call.stream?.getTracks().forEach(track => track.stop());
    call.pc?.close();
    this.$("audio").srcObject = null;
    this.$("audio").hidden = true;
    this.status(message);
    this.ui();
  }
}

// HA can load this file as both an extra module and a panel resource.
const hosts = new Set();
let controls;
function positionControls() {
  if (!controls) return;
  const root = document.querySelector("home-assistant");
  const host = Array.from(hosts).reverse().find(item => item.isConnected && item.ha);
  const ha = host?.ha || root?.hass;
  const global = !!ha?.panels?.["arcane-intercom"];
  if (!host && controls.recorder?.state === "recording") controls.recorder.stop();
  if (!host && !global) {
    controls.remove();
    return;
  }
  controls.ha = ha;
  controls.background = !host;
  const floating = !host || !!controls.incoming || !!controls.active || !!controls.playing;
  const parent = floating ? document.body : host.slotElement;
  controls.toggleAttribute("floating", floating);
  controls.hidden = floating && !(controls.active || controls.incoming || controls.playing || controls.busy);
  if (controls.parentNode !== parent) {
    parent.append(controls);
    const audio = controls.$("audio");
    if (controls.playing || audio.srcObject) audio.play().catch(() => {});
  }
  for (const item of hosts) {
    item.note.hidden = item === host && !floating;
    item.note.textContent = floating ? "Use the floating intercom controls." : "Intercom is open elsewhere on this page.";
  }
}

class IntercomHost extends HTMLElement {
  constructor() {
    super();
    const panel = this.localName === "arcane-intercom-panel";
    this.attachShadow({mode:"open"}).innerHTML = `
      <style>
        :host{display:block}
        main.panel{max-width:640px;margin:auto;padding:16px}
        header{display:flex;align-items:center;gap:12px;padding:8px;
          color:var(--app-header-text-color);background:var(--app-header-background-color)}
        p{padding:16px;color:var(--secondary-text-color)}
      </style>
      ${panel ? "<header><ha-menu-button></ha-menu-button>Arcane Intercom</header>" : ""}
      <main class="${panel ? "panel" : ""}"><p hidden></p><div></div></main>`;
    this.slotElement = this.shadowRoot.querySelector("div");
    this.note = this.shadowRoot.querySelector("p");
  }
  setConfig() {}
  getCardSize() { return 4; }
  set hass(value) {
    const first = !this.ha;
    this.ha = value;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = value;
    if (this.isConnected && first) this.activate();
    else if (this.isConnected) controls.ha = value;
  }
  set narrow(value) {
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = value;
  }
  connectedCallback() {
    hosts.add(this);
    if (this.ha) this.activate();
  }
  activate() {
    positionControls();
    controls.refresh();
  }
  disconnectedCallback() {
    hosts.delete(this);
    queueMicrotask(positionControls);
  }
}

if (!customElements.get("arcane-intercom-controls")) {
  customElements.define("arcane-intercom-controls", ArcaneIntercom);
  controls = document.createElement("arcane-intercom-controls");
  customElements.define("arcane-intercom", IntercomHost);
  customElements.define("arcane-intercom-panel", class extends IntercomHost {});
  window.customCards ||= [];
  window.customCards.push({type:"arcane-intercom", name:"Arcane Intercom", description:"Call or broadcast to Arcane screens and online users."});
  // Follow HA login, logout and panel updates even when no card is mounted.
  positionControls();
  setInterval(positionControls, 2500);
}
