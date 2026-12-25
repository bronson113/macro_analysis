import {defineConfig} from '@playwright/test'

const baseURL = process.env.TEST_SITE || 'http://127.0.0.1:4182/'
export default defineConfig({
  testDir:'./e2e',
  workers:2,
  retries:0,
  use:{baseURL, trace:'retain-on-failure'},
  webServer: process.env.TEST_SITE ? undefined : {
    command:'npm run preview -- --host 127.0.0.1 --port 4182 --strictPort --bypass-lock',
    url:baseURL,
  },
})
