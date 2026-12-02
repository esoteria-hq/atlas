"""Bounded action evidence from the live element and form, hashed for dispatch-time checks. A
password or payment field's value is "<redacted>" when it holds anything, as Grok Bot's driver
writes it (sand-browser-driver.mjs:1686-1702)."""

from cloud_computer.credential_fields import SECRET

SCRIPT = (
    """function() {
"""
    + SECRET
    + """
 const element = this, form = element.form || element.closest('form');
 const text = node => (node?.innerText || node?.textContent || '').trim();
 const labelledBy = node => (node?.getAttribute('aria-labelledby') || '').split(/\\s+/)
  .filter(Boolean).slice(0,10).map(id => text(document.getElementById(id))).join(' ');
 const label = node => node ? (node.getAttribute('aria-label') || labelledBy(node) ||
  [...(node.labels || [])].map(text).join(' ') || text(node.closest('label')) ||
  node.innerText || node.name || '').trim() : '';
 const control = element.matches('input,textarea,select,button') ? element :
  element.querySelector('input,textarea,select,button');
 const group = (control || element).closest('fieldset,[role="radiogroup"]');
 const fields = form ? [...form.querySelectorAll('input,textarea,select')]
  .filter(field => field.type !== 'hidden')
  .slice(0,30).map(field => ({
   name: field.name, type: field.type, value: !secretField(field) ?
     String(field.value).slice(0,4000) : String(field.value).length ? '<redacted>' : ''
 })) : [];
 return JSON.stringify({url: location.href, title: document.title,
   tag: element.tagName, label: (label(element) || label(control)).slice(0,1000),
   role: element.getAttribute('role') || control?.getAttribute('role') || '',
   type: control?.type || '', checked: control?.checked,
   group: (text(group?.querySelector('legend')) || label(group)).slice(0,1000),
   href: element.href || '', action: form ? form.action : '', fields});
}"""
)
