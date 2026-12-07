// Tiny app under test for cart.spec.ts.
import { createServer } from 'node:http';

const page = `<h1>Shop</h1>
<button onclick="count.textContent = +count.textContent + 1">Add</button>
<span id="count" data-testid="count">0</span>`;

createServer((_, res) => {
  res.writeHead(200, { 'content-type': 'text/html' });
  res.end(page);
}).listen(3000);
