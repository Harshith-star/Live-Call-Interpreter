import { defineConfig } from 'vite';
export default defineConfig({server: {host:'127.0.0.1',port:5173,proxy:{
  '/api/auth':'http://127.0.0.1:3001', '/api':'http://127.0.0.1:8000'
}}});
