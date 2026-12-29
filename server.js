// Serves the game and links two devices in the same room. Run: npm install && npm start
const http=require('http'),fs=require('fs'),path=require('path'),{WebSocketServer}=require('ws');
const FILES={'/':'index.html','/index.html':'index.html','/assets.js':'assets.js','/voices.js':'voices.js','/faces.js':'faces.js','/three.min.js':'three.min.js'};
const server=http.createServer((q,r)=>{const f=FILES[q.url.split('?')[0]];if(!f){r.writeHead(404);return r.end('Not found')}
  r.writeHead(200,{'Content-Type':f.endsWith('.js')?'text/javascript; charset=utf-8':'text/html; charset=utf-8','Cache-Control':'no-cache'});
  if(q.method==='HEAD')return r.end();fs.createReadStream(path.join(__dirname,f)).pipe(r)});
const wss=new WebSocketServer({server,path:'/ws',maxPayload:4096}),rooms=new Map();let nextId=1;
wss.on('connection',(ws,q)=>{
  const code=new URL(q.url,'http://x').searchParams.get('room')||'';
  if(!/^[0-9]{4,8}$/.test(code))return ws.close(4000,'bad room');
  const room=rooms.get(code)||new Map();
  if(room.size>=2)return ws.close(4001,'full');
  rooms.set(code,room);const id='p'+String(nextId++).padStart(9,'0');room.set(id,ws);
  const tell=m=>{const s=JSON.stringify(m);for(const[k,w]of room)if(k!==id&&w.readyState===1)w.send(s)};
  ws.last=null;ws.alive=true;ws.send(JSON.stringify({you:id,peers:[...room].filter(([k,w])=>k!==id&&w.last).map(([k,w])=>({id:k,p:w.last}))}));
  let budget=60;const refill=setInterval(()=>budget=60,1000);
  ws.on('message',d=>{if(--budget<0)return;let p;try{p=JSON.parse(d)}catch{return}if(!p||typeof p!=='object')return;ws.last=p;tell({id,p})});
  ws.on('pong',()=>ws.alive=true);ws.on('error',()=>{});
  ws.on('close',()=>{clearInterval(refill);room.delete(id);tell({id,gone:1});if(!room.size)rooms.delete(code)})});
setInterval(()=>{for(const w of wss.clients){if(!w.alive)w.terminate();else{w.alive=false;w.ping()}}},10000);
const port=process.env.PORT||3000;server.listen(port,()=>console.log('Hey-Hey Island on port '+port));
