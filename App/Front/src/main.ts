import { createSSRApp } from "vue";
import App from "./App.vue";

// Polyfill Buffer for mqtt package on App/H5
import { Buffer } from "buffer";
const g = typeof global !== "undefined" ? global : typeof window !== "undefined" ? window : {};
if (!(g as any).Buffer) {
  (g as any).Buffer = Buffer;
}

// Polyfill requestAnimationFrame for uni-app App (no browser DOM)
const gg: any = g;
if (typeof requestAnimationFrame === "undefined") {
  gg.requestAnimationFrame = (cb: FrameRequestCallback) => setTimeout(cb, 16);
  gg.cancelAnimationFrame = (id: number) => clearTimeout(id);
}

export function createApp() {
  const app = createSSRApp(App);
  return {
    app,
  };
}
