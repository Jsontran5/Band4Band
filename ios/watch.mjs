import { build } from 'vite'
import path from 'node:path'

// Keep the preview separate from the desktop build and any local environment files.
const root = path.resolve(process.argv[2])
await build({
  root, configFile: false, envFile: false, publicDir: false,
  logLevel: 'warn',
  build: {
    outDir: path.resolve(process.argv[3]), emptyOutDir: false,
    write: false, watch: {buildDelay: 150},
    chunkSizeWarningLimit: 1000,
    rollupOptions: {onwarn(warning, warn) {
      if (warning.code !== 'MODULE_LEVEL_DIRECTIVE') warn(warning)
    }}
  },
  plugins: [{
    name: 'send-iphone-preview',
    enforce: 'post',
    generateBundle: {order: 'post', handler(_, bundle) {
      const files = {}
      for (const [name, asset] of Object.entries(bundle)) {
        if (name !== 'index.html' && !/^assets\/[\w.-]+\.(js|css|woff2)$/.test(name)) continue
        files[name] = Buffer.from(asset.type === 'chunk' ? asset.code : asset.source).toString('base64')
      }
      if (!files['index.html']) this.error('Missing preview index')
      process.stdout.write(JSON.stringify(files) + '\n')
    }}
  }]
})
