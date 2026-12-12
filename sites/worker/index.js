const definitions = [];
const str = {type:'string'};
const videoInput = {type:'string',description:'BV 号、B 站视频链接、b23.tv 短链或整段分享文案'};
const pageArg = {type:'integer',minimum:1};
function define(name,description,properties,required) {
  definitions.push({name,description,inputSchema:{type:'object',properties,required,additionalProperties:false}});
}
define('bili_video_frame','按分 P 和秒数获取实际画面，返回 PNG 和实际时间',{bvid:videoInput,page:pageArg,seconds:{type:'number',minimum:0},max_width:{type:'integer',minimum:640,maximum:1920}},['bvid','seconds']);
define('bili_search','搜索 B 站视频',{keyword:{type:'string',minLength:1,maxLength:200},page:{type:'integer',minimum:1,maximum:20}},['keyword']);
define('bili_whoami','查看已授权的 B 站账号登录状态',{},[]);
define('bili_mentions','按用户要求读取该账号的 @我的 消息',{limit:{type:'integer',minimum:1,maximum:50}},[]);
define('bili_video_info','读取视频详情和分 P 列表',{bvid:videoInput},['bvid']);
define('bili_subtitles','读取平台字幕；输入以「转写 」开头时独立识别音轨，按 next_offset 翻页',{bvid:videoInput,page:pageArg,start:{type:'number',minimum:0},end:{type:'number',minimum:0},language:str,offset:{type:'integer',minimum:0},limit:{type:'integer',minimum:1,maximum:150}},['bvid']);
define('bili_comments','按页读取顶层评论；传入顶层评论的 root_id 可分页读取楼中楼',{bvid:videoInput,page:pageArg,limit:{type:'integer',minimum:1,maximum:20},order:{enum:['like','time']},root_id:{type:'string',pattern:'^[1-9][0-9]{0,19}$'}},['bvid']);
define('bili_transcribe','从分 P 音轨独立转写；processing 时稍后重复调用，成功后按 next_offset 翻页',{bvid:videoInput,page:pageArg,language:str,offset:{type:'integer',minimum:0},limit:{type:'integer',minimum:1,maximum:150}},['bvid']);
export default {async fetch(req, env) {
  const path=new URL(req.url).pathname;
  if(path.startsWith('/linux/') && req.method==='POST') return linux(req,env,path);
  if(path==='/')return new Response('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>B站学习助手</title><main style="max-width:36rem;margin:12vh auto;padding:1rem;font:18px/1.7 system-ui"><h1>B站学习助手</h1><p>在项目聊天里粘贴视频分享链接，读取详情、平台字幕和评论，或从音轨生成带时间戳的转写。</p></main>',{headers:{'content-type':'text/html; charset=utf-8'}});
  if(path!=='/mcp'||req.method!=='POST')return new Response('Not found',{status:404});
  let msg;
  try {msg=await req.json()} catch {return Response.json({jsonrpc:'2.0',id:null,error:{code:-32700,message:'Invalid JSON'}})}
  if(!msg||typeof msg!=='object')return Response.json({jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid request'}});
  const reply=result=>Response.json({jsonrpc:'2.0',id:msg.id??null,result});
  if(msg.method==='server/discover')return reply({supportedVersions:['2026-07-28'],capabilities:{tools:{}}});
  if(msg.method==='initialize')return reply({protocolVersion:'2025-03-26',serverInfo:{name:'bili-study-cloud',version:'0.1.0'},capabilities:{tools:{}}});
  if(msg.method?.startsWith('notifications/'))return new Response(null,{status:202});
  if(msg.method==='tools/list')return reply({tools:definitions});
  if(msg.method==='tools/call'&&definitions.some(d=>d.name===msg.params?.name)){
    try {
      const result = await dispatch(env, msg.params);
      const content = [];
      if (msg.params.name === 'bili_video_frame' && result.frame_png) {
        content.push({type:'image', mimeType:'image/png', data:result.frame_png});
        delete result.frame_png;
      }
      content.unshift({type:'text',text:JSON.stringify(result)});
      return reply({content});
    }
    catch(e){return reply({isError:true,content:[{type:'text',text:String(e.message)}]});}
  }
  return Response.json({jsonrpc:'2.0',id:msg.id??null,error:{code:-32601,message:'Unknown method or tool'}});
}};

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function dispatch(env, params) {
  // Existing clients may retain the original three-tool catalog until refreshed.
  if (params.name === 'bili_subtitles' && /^转写\s+/u.test(params.arguments?.bvid)) {
    params = {name:'bili_transcribe',arguments:{...params.arguments,bvid:params.arguments.bvid.replace(/^转写\s+/u,'')}};
  }
  if(params.name==='bili_transcribe' && !env.DASHSCOPE_API_KEY)
    throw Error('请在私有 Sites 配置北京地域的 DASHSCOPE_API_KEY 并重新部署');
  const bucket = env.BUCKET;
  const id = crypto.randomUUID();
  const key = 'jobs/' + id;
  const resultKey = 'results/' + id;
  await bucket.put(key, JSON.stringify({id, name:params.name, args:params.arguments || {}, expires:Date.now()+28000}));
  try {
    for (let i=0; i<28; i++) {
      await delay(900);
      const result = await bucket.get(resultKey);
      if (result) {
        const value = await result.json();
        if (value.error) throw Error(value.error);
        return value.data;
      }
    }
    throw Error('Linux 客户端未在时限内返回');
  } finally {
    await bucket.delete([key,resultKey]);
  }
}
async function linux(req, env, path) {
  if (!env.LINUX_AGENT_TOKEN || req.headers.get('X-Linux-Agent')!==env.LINUX_AGENT_TOKEN) return new Response(null,{status:403});
  if(path.startsWith('/linux/paraformer/')) {
    try {return await paraformer(req,env,path);}
    catch(e) {return Response.json({error:e instanceof ProviderError ? e.message : '百炼服务连接或响应异常'},{status:502});}
  }
  const bucket=env.BUCKET;
  if(path==='/linux/v2/next') {
    const keys=await bucket.list({prefix:'jobs/'});
    for(const entry of keys.objects) {
      const obj=await bucket.get(entry.key);
      if(!obj) continue;
      const job=await obj.json();
      if(Date.now()>job.expires) {await bucket.delete([entry.key,'results/'+job.id]);continue;}
      if(!await bucket.head('results/'+job.id)) {
        const keyBytes = Uint8Array.from(atob(env.SECONDARY_CLIENT_KEY), c=>c.charCodeAt(0));
        const key = await crypto.subtle.importKey('raw',keyBytes,'AES-GCM',false,['encrypt']);
        const nonce = crypto.getRandomValues(new Uint8Array(12));
        const enc = new TextEncoder();
        const sealed = await crypto.subtle.encrypt({name:'AES-GCM',iv:nonce,additionalData:enc.encode(job.id)},key,enc.encode(env.BILI_SECONDARY_SESSION));
        const base64 = bytes => btoa(String.fromCharCode(...bytes));
        return Response.json({...job,nonce:base64(nonce),session:base64(new Uint8Array(sealed))},{headers:{'Cache-Control':'no-store'}});
      }
    }
    return new Response(null,{status:204});
  }
  if(path==='/linux/finish') {
    const {id,data,error}=await req.json();
    if(typeof id!=='string'||!/^[a-f0-9-]{36}$/.test(id))return new Response(null,{status:400});
    if(!await bucket.head('jobs/'+id))return new Response(null,{status:410});
    await bucket.put('results/'+id,JSON.stringify({data,error}));
    return new Response(null,{status:204});
  }
  return new Response(null,{status:404});
}

class ProviderError extends Error {}
async function paraformer(req,env,path) {
  if(!env.DASHSCOPE_API_KEY) return Response.json({error:'未配置百炼北京地域密钥'},{status:503});
  const base='https://dashscope.aliyuncs.com/api/v1';
  const headers={Authorization:'Bearer '+env.DASHSCOPE_API_KEY,'Content-Type':'application/json'};
  const model='paraformer-v2';
  async function request(endpoint, options={}) {
    const response=await fetch(base+endpoint,{...options,headers:{...headers,...options.headers},redirect:'manual'});
    const body=await response.json();
    if(!response.ok || body.code) {
      const code=String(body.code||'').replace(/[^a-zA-Z0-9_.-]/g,'').slice(0,80);
      throw new ProviderError('百炼 HTTP '+response.status+' '+code);
    }
    return body;
  }
  const noStore={headers:{'Cache-Control':'no-store'}};
  if(path==='/linux/paraformer/upload') {
    const body=await request('/uploads?action=getPolicy&model='+model);
    return Response.json(body.data,noStore);
  }
  const input=await req.json();
  if(path==='/linux/paraformer/start') {
    if(typeof input.object!=='string'||!/^oss:\/\/[a-zA-Z0-9_./-]+$/.test(input.object)||
       !/^(auto|[a-z]{2,3})$/.test(input.language))return new Response(null,{status:400});
    const parameters={channel_id:[0]};
    if(input.language!=='auto')parameters.language_hints=[input.language];
    const body=await request('/services/audio/asr/transcription',{method:'POST',
      headers:{'X-DashScope-Async':'enable','X-DashScope-OssResourceResolve':'enable'},
      body:JSON.stringify({model,input:{file_urls:[input.object]},parameters})});
    return Response.json({id:body.output.task_id},noStore);
  }
  if(path!=='/linux/paraformer/status'||!/^[-a-zA-Z0-9]{1,128}$/.test(input.id))return new Response(null,{status:400});
  const {output}=await request('/tasks/'+input.id);
  if(['PENDING','RUNNING'].includes(output.task_status))return Response.json({status:'processing'});
  const result=output.results?.[0];
  if(output.task_status!=='SUCCEEDED'||result?.subtask_status!=='SUCCEEDED') {
    const code=String(result?.code||output.code||output.task_status).replace(/[^a-zA-Z0-9_.-]/g,'').slice(0,80);
    throw new ProviderError('百炼任务未成功 '+code);
  }
  const url=new URL(result.transcription_url);
  if(url.protocol!=='https:'||!url.hostname.endsWith('.aliyuncs.com')||url.username||url.password||url.port)
    throw new ProviderError('百炼结果地址异常');
  const response=await fetch(url,{redirect:'manual'});
  if(!response.ok)throw new ProviderError('百炼转写结果 HTTP '+response.status);
  const data=await response.json();
  const segments=data.transcripts.flatMap(track=>track.sentences.map(s=>{
    if(!Number.isFinite(s.begin_time)||!Number.isFinite(s.end_time)||s.end_time<s.begin_time||typeof s.text!=='string')
      throw new ProviderError('百炼结果缺少有效时间戳');
    return {from:s.begin_time/1000,to:s.end_time/1000,text:s.text};
  }));
  return Response.json({status:'ok',segments},noStore);
}
