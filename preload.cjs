const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('grammaonlinux', {
  onText: (fn) => ipcRenderer.on('text', (_e, text) => fn(text)),
  lint: (text) => ipcRenderer.invoke('lint', text),
  copy: (text) => ipcRenderer.invoke('copy', text),
  clipboard: () => ipcRenderer.invoke('clipboard'),
  addWord: (word) => ipcRenderer.invoke('add-word', word),
  openGrammarly: (text) => ipcRenderer.invoke('open-grammarly', text),
});
