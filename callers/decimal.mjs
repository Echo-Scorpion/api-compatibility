// An independent client applied to the plain generated SDK result, using only Node.
import { readFileSync } from 'node:fs';

const {side,body}=JSON.parse(readFileSync(0,'utf8'));
const received=JSON.parse(body);
let result;
try {
  // The old view called trim before formatting two-place strings.
  const amount=side==='previous'?received.on_hand.trim():received.on_hand;
  if (typeof amount==='string') {
    if(!/^-?[0-9]+\.[0-9]{2}$/.test(amount))throw RangeError('Expected two decimal places');
  } else if(side!=='proposed'||!Number.isSafeInteger(amount)) {
    throw RangeError('Cannot prove cents from a floating-point amount');
  }
  result={outcome:'accepted',body,isolated:false};
} catch(error) {
  result={outcome:'rejected',isolated:false,
    issues:[{path:['on_hand'],code:error.name,message:error.message}]};
}
process.stdout.write(JSON.stringify(result));
