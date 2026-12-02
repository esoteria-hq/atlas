"""Native disabled state and inherited ARIA disabling across composed DOM ancestry."""

DISABLED = """function(node) {
 if (node.matches(':disabled')) return true;
 for (let depth=0; node && depth<512; depth++) {
   if (node.matches('[aria-disabled="true" i]')) return true;
   node=node.parentElement || node.getRootNode().host;
 }
 return !!node;
}"""
