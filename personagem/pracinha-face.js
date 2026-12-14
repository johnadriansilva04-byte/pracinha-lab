/* Rosto procedural do Pracinha — canvas 2D, sem React.
 * Dois olhos de linha de frequência, boca-espectro, olhar que segue o
 * cursor, pisca, spinner de pensar e paleta verde -> âmbar -> vermelho
 * conforme a paciência. Estados: idle, speaking, listening, thinking,
 * working, happy, error.
 */
(function () {
  class PracinhaFace {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.w = canvas.width;
      this.h = canvas.height;
      this.state = "idle";
      this.patience = 1;
      this.gaze = { x: 0, y: 0 };
      this.blink = 0;
      this.t = 0;
      this.spin = 0;
      this.running = false;
      this._nextBlink = 0;
      this._loop = this._loop.bind(this);
      this.start();
    }

    start() {
      if (this.running) return;
      this.running = true;
      requestAnimationFrame(this._loop);
    }

    destroy() {
      this.running = false;
    }

    setState(state) {
      this.state = state;
    }

    setPatience(value) {
      this.patience = Math.max(0, Math.min(1, Number(value)));
    }

    lookAt(x, y) {
      const r = this.canvas.getBoundingClientRect();
      this.gaze.x = Math.max(-1, Math.min(1, (x - (r.left + r.width / 2)) / (r.width / 2)));
      this.gaze.y = Math.max(-1, Math.min(1, (y - (r.top + r.height / 2)) / (r.height / 2)));
    }

    mood() {
      if (this.patience > 0.66) return "calmo";
      if (this.patience > 0.33) return "impaciente";
      return "furioso";
    }

    color() {
      return `hsl(${120 * this.patience} 78% 58%)`;
    }

    _loop(ts) {
      if (!this.running) return;
      this.t = ts / 1000;
      if (this.state === "thinking" || this.state === "working") this.spin += 0.07;
      if (!this._nextBlink) this._nextBlink = this.t + 2.2 + Math.random() * 2.4;
      if (this.t > this._nextBlink) {
        this.blink = 0.16;
        this._nextBlink = this.t + 2.4 + Math.random() * 3;
      }
      if (this.blink > 0) this.blink = Math.max(0, this.blink - 0.016);
      this._draw();
      requestAnimationFrame(this._loop);
    }

    _draw() {
      const c = this.ctx, w = this.w, h = this.h;
      c.clearRect(0, 0, w, h);
      const g = c.createRadialGradient(w / 2, h * 0.44, 8, w / 2, h * 0.44, w * 0.72);
      g.addColorStop(0, "rgba(20,30,25,.96)");
      g.addColorStop(1, "rgba(7,11,9,.99)");
      c.fillStyle = g;
      c.fillRect(0, 0, w, h);

      const col = this.color();
      c.strokeStyle = col;
      c.lineWidth = 2;
      this._roundRect(12, 8, w - 24, h - 18, 18);
      c.stroke();

      const eyeY = h * 0.39;
      const eyeDX = w * 0.22;
      const eyeW = w * 0.19;
      const blinkScale = this.blink > 0 ? 0.12 : 1;
      for (const side of [-1, 1]) {
        const ex = w / 2 + side * eyeDX;
        c.save();
        c.translate(ex, eyeY);
        c.scale(1, blinkScale);
        c.strokeStyle = col;
        c.lineWidth = 2;
        c.beginPath();
        for (let i = 0; i <= 26; i++) {
          const x = -eyeW / 2 + (eyeW * i) / 26;
          const amp = this.state === "listening" ? 4.2 : 2.2;
          const y = Math.sin(i * 0.55 + this.t * 3 + side) * amp + this.gaze.y * 3;
          if (i) c.lineTo(x, y); else c.moveTo(x, y);
        }
        c.stroke();
        c.fillStyle = col;
        c.beginPath();
        c.arc(this.gaze.x * eyeW * 0.22, this.gaze.y * 3, 2.6, 0, Math.PI * 2);
        c.fill();
        c.restore();
      }

      const mx = w * 0.28, mw = w * 0.44, my = h * 0.67;
      const bars = 20;
      for (let i = 0; i < bars; i++) {
        let amp = 0.12 + 0.06 * Math.abs(Math.sin(this.t * 2 + i * 0.3));
        if (this.state === "speaking") amp = 0.55 + 0.45 * Math.abs(Math.sin(this.t * 7 + i * 0.7));
        else if (this.state === "working") amp = 0.30 + 0.20 * Math.abs(Math.sin(this.t * 4 + i * 0.5));
        else if (this.state === "thinking") amp = 0.18 + 0.12 * Math.abs(Math.sin(this.t * 3 + i * 0.4));
        else if (this.state === "happy") amp = 0.25 + 0.15 * Math.abs(Math.sin(i * 0.4));
        else if (this.state === "error") amp = 0.07;
        const bh = 6 + amp * 22;
        const x = mx + (mw * i) / (bars - 1);
        c.strokeStyle = this.state === "error" ? "#ff5c5c" : col;
        c.lineWidth = 3;
        c.beginPath();
        c.moveTo(x, my - bh / 2);
        c.lineTo(x, my + bh / 2);
        c.stroke();
      }

      if (this.state === "thinking" || this.state === "working") {
        c.strokeStyle = col;
        c.lineWidth = 2.5;
        c.beginPath();
        c.arc(w - 24, 22, 8, this.spin, this.spin + Math.PI * 1.2);
        c.stroke();
      }

      if (this.state === "error") {
        c.strokeStyle = "#ff5c5c";
        c.lineWidth = 2.5;
        for (const side of [-1, 1]) {
          const ex = w / 2 + side * eyeDX;
          c.beginPath();
          c.moveTo(ex - 6, eyeY - 6); c.lineTo(ex + 6, eyeY + 6);
          c.moveTo(ex + 6, eyeY - 6); c.lineTo(ex - 6, eyeY + 6);
          c.stroke();
        }
      }

      c.fillStyle = "rgba(225,240,233,.62)";
      c.font = "10px monospace";
      c.textAlign = "center";
      c.fillText("PRACINHA · " + this.mood(), w / 2, h - 14);
    }

    _roundRect(x, y, w, h, r) {
      const c = this.ctx;
      c.beginPath();
      c.moveTo(x + r, y);
      c.arcTo(x + w, y, x + w, y + h, r);
      c.arcTo(x + w, y + h, x, y + h, r);
      c.arcTo(x, y + h, x, y, r);
      c.arcTo(x, y, x + w, y, r);
      c.closePath();
    }
  }
  window.PracinhaFace = PracinhaFace;
})();
