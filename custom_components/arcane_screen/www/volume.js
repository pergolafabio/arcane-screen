// Shared by the dashboard and the incoming PiPup call page.
function ArcaneLevel(channel, save, apply) {
  var level = 100, pending = 0, editing = false;
  var inputs = document.querySelectorAll('[data-volume="' + channel + '"]');
  function show(value) {
    level = value;
    Array.prototype.forEach.call(inputs, function (input) {
      input.value = value;
      input.nextElementSibling.textContent = value + '%';
    });
    if (apply) apply(value);
  }
  Array.prototype.forEach.call(inputs, function (input) {
    input.oninput = function () { editing = true; show(Number(input.value)); };
    input.onchange = function () {
      editing = false;
      pending++;
      save(level).then(function (response) {
        if (response && !response.ok) throw new Error('Volume not saved');
      }).catch(function () {
        input.nextElementSibling.textContent = 'Retry';
      }).finally(function () { pending--; });
    };
    input.onblur = function () { editing = false; };
  });
  this.sync = function (value) {
    if (!editing && !pending && typeof value === 'number') show(value);
  };
  show(level);
}

function ArcaneCallOutput(audio) {
  var context, source, gain, limiter, level = 100;
  this.unlock = function () {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!context && AC) context = new AC();
      if (context && context.state === 'suspended') context.resume();
    } catch (err) { /* Native playback remains available. */ }
  };
  function update() {
    var boost = gain && context.state === 'running' && level > 100;
    audio.volume = Math.min(1, level / 100);
    audio.muted = !!boost;
    if (gain) gain.gain.value = boost ? level / 100 : 0;
  }
  this.set = function (value) { level = value; update(); };
  this.play = function (stream) {
    audio.srcObject = stream;
    if (context) {
      try {
        source = context.createMediaStreamSource(stream);
        gain = context.createGain();
        limiter = context.createDynamicsCompressor();
        limiter.threshold.value = -3;
        limiter.knee.value = 0;
        limiter.ratio.value = 20;
        limiter.attack.value = 0.002;
        limiter.release.value = 0.15;
        source.connect(gain); gain.connect(limiter); limiter.connect(context.destination);
        context.onstatechange = update;
      } catch (err) { gain = null; }
    }
    update();
    audio.play().catch(function () {});
  };
  this.close = function () {
    audio.srcObject = null;
    if (context) { context.onstatechange = null; context.close(); }
    context = source = gain = limiter = null;
  };
}
