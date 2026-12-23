document.addEventListener('DOMContentLoaded', () => {
  if (!window.SSK_APP?.collaboration) return;
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = '專案協作';
  button.setAttribute('aria-haspopup', 'dialog');
  const workspace = new URL(window.SSK_APP.collaboration);
  const inWorkspace = window.parent !== window;
  button.addEventListener('click', () => {
    if (inWorkspace) window.parent.postMessage('ssk:open-collaboration', workspace.origin);
    else {
      workspace.pathname = '/__app/collab-page';
      location.assign(workspace);
    }
  });
  if (inWorkspace) {
    const sharePages = () => {
      const pages = [...document.querySelectorAll('#sitemap [data-screen-id]')].map(link => ({
        id: link.dataset.screenId, title: link.dataset.title || link.textContent.trim()
      }));
      window.parent.postMessage({type:'ssk:project-pages', pages}, workspace.origin);
    };
    window.addEventListener('message', event => {
      if (event.source !== window.parent || event.origin !== workspace.origin) return;
      if (event.data === 'ssk:focus-collaboration-button') button.focus({preventScroll:true});
      if (event.data === 'ssk:request-project-pages') sharePages();
      if (event.data?.type === 'ssk:open-project-page' && typeof event.data.id === 'string') {
        const tabs = {notes:'lightbox-panel-designer', designs:'lightbox-panel-designs', spec:'lightbox-panel-sa'};
        const tab = Object.prototype.hasOwnProperty.call(tabs, event.data.section) ? tabs[event.data.section] : undefined;
        const opened = window.sskLightbox?.openPage(event.data.id, {tab, trigger:button});
        window.parent.postMessage({type:'ssk:project-page-result', opened:Boolean(opened)}, workspace.origin);
      }
      if (event.data === 'ssk:refresh-document') location.reload();
      if (event.data === 'ssk:refresh-shared-items') {
        window.sskFill?.reloadReview();
        document.dispatchEvent(new Event('ssk-shared-items-update'));
      }
    });
    sharePages();
  }
  const toolbar = document.querySelector('.ssk-review-right');
  const welcome = document.querySelector('.ssk-collab-welcome');
  if (!toolbar) {
    button.style.cssText = 'position:fixed;z-index:2000;top:1rem;right:1rem;padding:.5em .8em;font:14px system-ui;cursor:pointer';
  }
  (toolbar || welcome || document.body).append(button);
  if (welcome) {
    const ping = () => fetch('/__app/ping', {headers:{'X-SSK-Token':window.SSK_APP.token}}).catch(() => {});
    ping();
    setInterval(ping,30000);
  }
}, {once:true});
