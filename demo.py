"""Executa três processos CLI isolados e registra respostas HTTP reais."""
import json,socket,subprocess,sys,tempfile,time
from pathlib import Path
from gtbank import http
from test_sprint1 import ADDRESS

def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
ports={r:port() for r in ['provider','legacy','api']};base={r:f'http://127.0.0.1:{p}' for r,p in ports.items()};processes=[];events=[]
with tempfile.TemporaryDirectory() as data:
    try:
        for role in ports:
            cmd=[sys.executable,'gtbank.py',role,'--port',str(ports[role]),'--data',data,'--provider',base['provider'],'--legacy',base['legacy']]
            processes.append(subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            for _ in range(100):
                try:
                    if http('GET',base[role]+'/health')[0]==200:break
                except OSError:time.sleep(.02)
            else:raise RuntimeError('Serviço não iniciou: '+role)
            events.append({'step':'health '+role,'response':http('GET',base[role]+'/health')})
        url=base['api']+'/v1/customers/cliente-sintetico/address-requests';headers={'Idempotency-Key':'demo-01'}
        first=http('POST',url,ADDRESS,headers);events.append({'step':'primeiro pedido','response':first})
        events.append({'step':'reenvio idêntico','response':http('POST',url,ADDRESS,headers)})
        other=json.loads(json.dumps(ADDRESS));other['address']['number']='200'
        events.append({'step':'mesma chave com outro conteúdo','response':http('POST',url,other,headers)})
        events.append({'step':'efeitos no legado','response':http('GET',base['legacy']+'/metrics')})
        assert events[-1]['response']==(200,{'writes':1}) and events[-2]['response'][0]==409 and events[3]['response']==events[4]['response']
        Path('evidencias/demonstracao-http.json').write_text(json.dumps(events,ensure_ascii=False,indent=2));print(json.dumps(events,ensure_ascii=False,indent=2))
    finally:
        for p in processes:p.terminate()
        for p in processes:p.communicate(timeout=5)
