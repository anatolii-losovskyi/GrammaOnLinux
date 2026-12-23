// A small Electron app to write in. It starts without any accessibility flag.
// Each line on stdin is JavaScript to run in the page. The result is printed.
const { app, BrowserWindow } = require('electron');
const readline = require('node:readline');

app.whenReady().then(async () => {
  const win = new BrowserWindow({ x: 100, y: 80, width: 800, height: 600, title: 'GOL target' });
  await win.loadFile('index.html');
  readline.createInterface({ input: process.stdin }).on('line', async (code) => {
    const value = await win.webContents.executeJavaScript(code).catch((e) => ({ error: String(e) }));
    console.log(`RESULT ${JSON.stringify(value ?? null)}`);
  });
  console.log('RESULT "ready"');
});
