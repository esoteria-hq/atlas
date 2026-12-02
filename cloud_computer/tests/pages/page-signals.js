// The test site changes only when its HTTP controller asks, then acknowledges completion.
function pageChangeApplied() {
  const signal = new URLSearchParams(location.search).get('change');
  return fetch('/page-signals/' + signal + '/applied', {method: 'POST'});
}
function onPageChange(action) {
  const signal = new URLSearchParams(location.search).get('change');
  if (!signal) return;
  async function poll() {
    const response = await fetch('/page-signals/' + signal);
    if (await response.text() !== 'go') {
      setTimeout(poll, 50);
      return;
    }
    if (await action() !== false) await pageChangeApplied();
  }
  poll();
}
