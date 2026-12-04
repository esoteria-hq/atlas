// A utility process that says the zone a new process's Intl reads, for main to read the clock's zone
// as it is now (time-zone.ts).
process.parentPort.postMessage(Intl.DateTimeFormat().resolvedOptions().timeZone);
