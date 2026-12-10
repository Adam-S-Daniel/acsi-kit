/* Lookups repeated across the views: an own-key test, a finite-number test and the guidance sections and skills lists. */
export const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
export const guidanceSections = (doc) => (doc.guidance && Array.isArray(doc.guidance.sections) ? doc.guidance.sections : []);
export const skillList = (doc) => (Array.isArray(doc.skills) ? doc.skills : []);
export const isNum = (x) => typeof x === 'number' && isFinite(x);
