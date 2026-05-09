import { defineConfig } from "vite";
import uni from "@dcloudio/vite-plugin-uni";
import path from "path";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [uni()],
  resolve: {
    alias: {
      // uni-app App 端不能打包 Node.js net/tls 模块，强制使用浏览器 ESM 构建
      mqtt: path.resolve(__dirname, "node_modules/mqtt/dist/mqtt.esm.js"),
    },
  },
});
