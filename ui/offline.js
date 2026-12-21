document.getElementById('reason').textContent = new URLSearchParams(location.search).get('reason') ?? '';
