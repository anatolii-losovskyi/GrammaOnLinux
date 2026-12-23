const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('live', {
  onState: (fn) => ipcRenderer.on('state', (_e, s) => fn(s)),
  toggle: () => ipcRenderer.send('live-toggle'),
  fix: (issue, fix) => ipcRenderer.send('live-fix', { issue, fix }),
  ignore: (issue) => ipcRenderer.send('live-ignore', issue),
  addWord: (issue) => ipcRenderer.send('live-add-word', issue),
  hold: (held) => ipcRenderer.send('live-hold', held),
  size: (height) => ipcRenderer.send('live-size', height),
  drag: (phase, x, y) => ipcRenderer.send('live-drag', { phase, x, y }),
  pause: () => ipcRenderer.send('live-pause'),
  block: () => ipcRenderer.send('live-block'),
});
