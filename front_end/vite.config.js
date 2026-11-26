import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// Vite build/dev-server config; the React plugin adds JSX transform and fast refresh.
export default defineConfig({
  plugins: [react()],
})
