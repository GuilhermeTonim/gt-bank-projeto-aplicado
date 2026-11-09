"""Reproduz a Sprint 1 com processos CLI e conserva evidências brutas."""
import json, platform, socket, subprocess, sys, tempfile, time, hashlib
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from gtbank import http
from test_sprint1 import ADDRESS
E=Path('evidencias');E.mkdir(exist_ok=True)
def now():return datetime.now(ZoneInfo('America/Sao_Paulo')).isoformat(timespec='seconds')
def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def dump(name,obj): (E/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
ports={r:port() for r in ['provider','legacy','api']}
urls={r:f'http://127.0.0.1:{p}' for r,p in ports.items()}
processes=[];environment=[];events=[];lines=['GT BANK | R02 | EXECUÇÃO REAL DOS SERVIÇOS', 'Coleta: '+now(),'Python '+platform.python_version()+' | '+platform.system(), 'Três processos CLI; dados temporários e sintéticos.','']
started=now()
with tempfile.TemporaryDirectory(prefix='gtbank-sprint1-') as data:
    try:
        for role in ports:
            args=['gtbank.py',role,'--port',str(ports[role]),'--data',data,'--provider',urls['provider'],'--legacy',urls['legacy']]
            proc=subprocess.Popen([sys.executable]+args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);processes.append(proc)
            for _ in range(100):
                try:
                    if http('GET',urls[role]+'/health')[0]==200:break
                except OSError:time.sleep(.02)
            else:raise RuntimeError('Serviço não iniciou: '+role)
            status,body=http('GET',urls[role]+'/health')
            record={'role':role,'pid':proc.pid,'command':[sys.executable]+args,'url':urls[role]+'/health','status':status,'body':body,'collected_at':now()};environment.append(record)
            lines += [f'PROCESSO {role} | PID {proc.pid}',f'python3 gtbank.py {role} --port {ports[role]} ...',f'GET {record["url"]}',f'HTTP {status} '+json.dumps(body),'']
        (E/'R02-inicializacao.log').write_text('\n'.join(lines)+'\n')
        dump('ambiente-v16.json',{'started_at':started,'collected_at':now(),'services':environment})
        (E/'R02-disponibilidade.log').write_text('GT BANK | R02 | RESULTADO DA DISPONIBILIDADE\nColeta: '+now()+'\n\n'+'\n\n'.join(f'GET {r["url"]}\nHTTP {r["status"]} '+json.dumps(r['body']) for r in environment)+'\n\nACEITE: 3/3 serviços responderam HTTP 200 e status ok.\n')
        url=urls['api']+'/v1/customers/cliente-sintetico/address-requests';headers={'Idempotency-Key':'entrega-v16'}
        for label,body in [('primeiro pedido',ADDRESS),('reenvio idêntico',ADDRESS),('outro conteúdo',{'address':{**ADDRESS['address'],'number':'200'}})]:
            status,response=http('POST',url,body,headers);events.append({'step':label,'method':'POST','url':url,'headers':headers,'payload':body,'status':status,'response':response,'at':now()})
        status,body=http('GET',urls['legacy']+'/metrics');events.append({'step':'contador do legado','method':'GET','url':urls['legacy']+'/metrics','status':status,'response':body,'at':now()})
        assert [e['status'] for e in events]==[200,200,409,200]
        assert events[0]['response']==events[1]['response'] and body['writes']==1
        dump('idempotencia-v16.json',events)
        out=['GT BANK | R03 | REQUISIÇÕES HTTP REAIS','Coleta: '+now(),'Cliente sintético | Idempotency-Key: entrega-v16','']
        for e in events:out += [e['step'].upper()+' | '+e['method']+' | HTTP '+str(e['status']),json.dumps(e['response'],ensure_ascii=False),'']
        out+=['ACEITE: mesmo request_id no reenvio; conflito 409; writes = 1.']
        (E/'R03-http.log').write_text('\n'.join(out)+'\n')
    finally:
        for proc in processes:proc.terminate()
        for proc in processes:proc.communicate(timeout=5)
run=subprocess.run([sys.executable,'test_sprint1.py'],capture_output=True,text=True)
(E/'console-testes-v16.txt').write_text(run.stdout+run.stderr)
assert run.returncode==0,run.stdout+run.stderr
report=json.loads((E/'testes-sprint1.json').read_text())
assert report['passed']==10 and report['errors']==report['failures']==0
(E/'R03-testes.log').write_text('GT BANK | R03 | SAÍDA REAL DA SUÍTE\nComando: python3 test_sprint1.py\nColeta: '+now()+'\n\n'+(E/'testes-sprint1.txt').read_text()+'\nExecução local; 10 casos, sem falhas ou erros.\nA campanha H1–H5 de 50 execuções continua na Sprint 3.\n')
contract=json.loads(Path('docs/contrato-api.json').read_text());das=Path('docs/DAS-inicial.md').read_text()
sections=['## Componentes e responsabilidades','## Fluxo e concorrência','## Estados','## Contratos','## Decisões e consequências']
assert all(s in das for s in sections) and contract['openapi']=='3.0.3'
checks={'reviewed_at':now(),'openapi':contract['openapi'],'das_sections':sections,'files':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path('gtbank.py'),Path('test_sprint1.py'),Path('docs/DAS-inicial.md'),Path('docs/contrato-api.json')]},'tests':report,'scope':'R01 R02 R03; H2–H5 ainda não validadas'}
dump('validacao-v16.json',checks)
print('R01: DAS e OpenAPI conferidos. R02: três processos HTTP 200. R03: 10 testes aprovados; reenvio 200, conflito 409 e writes=1.')
print('Coleta: '+now())
