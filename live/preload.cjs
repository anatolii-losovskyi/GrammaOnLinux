const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('live', {
  onState: (fn) => ipcRenderer.on('state', (_e, s) => fn(s)),
  toggle: () => ipcRenderer.send('live-toggle'),
  fix: (issue, fix) => ipcRenderer.send('live-fix', { issue, fix }),
  ignore: (issue) => ipcRenderer.send('live-ignore', issue),
  addWord: (issue) => ipcRenderer.send('live-add-word', issue),
  block: () => ipcRenderer.send('live-block'),
});
