importScripts('vendor/pyodide/pyodide.js');
const ready=(async()=>{
  const runtime=await loadPyodide({indexURL:'vendor/pyodide/'});
  const [code,graph]=await Promise.all([fetch('engine.py').then(r=>r.text()),fetch('graph.json').then(r=>r.text())]);
  runtime.globals.set('graph_json',graph);
  runtime.runPython(code+'\nimport json\nnet=Network(json.loads(graph_json))\ndel graph_json');
  return runtime;
})();
self.onmessage=async({data:{id,payload}})=>{
 try{const runtime=await ready;runtime.globals.set('payload_json',JSON.stringify(payload));
 const result=runtime.runPython('json.dumps(action(net,json.loads(payload_json)))');postMessage({id,result:JSON.parse(result)})}
 catch(error){postMessage({id,error:String(error.message).split('\n').filter(Boolean).pop()})}
};
