"""Testes HTTP reais, portas efêmeras e bancos temporários isolados."""
import copy, io, json, platform, tempfile, threading, time, unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from gtbank import http, make_server
ADDRESS = {"address": {"street": "Rua Sintetica", "number": "100", "city": "Cidade Teste", "state": "MG", "postal_code": "38400001"}}
class Sprint1(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.servers=[]
        self.provider=self.start('provider'); self.legacy=self.start('legacy')
        self.api=self.start('api',provider=self.provider,legacy=self.legacy)
    def start(self,role,**kwargs):
        server=make_server(role,Path(self.temp.name)/(role+'.sqlite3'),**kwargs)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True)
        thread.start();self.servers.append((server,thread))
        return f'http://127.0.0.1:{server.server_port}'
    def tearDown(self):
        for server,thread in reversed(self.servers):
            server.shutdown();server.server_close();thread.join(timeout=3)
        self.temp.cleanup()
    def post(self,key='sprint1',payload=None,api=None,customer='cliente-sintetico'):
        return http('POST',(api or self.api)+f'/v1/customers/{customer}/address-requests',payload or ADDRESS,{'Idempotency-Key':key})
    def writes(self):return http('GET',self.legacy+'/metrics')[1]['writes']
    def test_01_services_and_flow(self):
        for url in [self.api,self.provider,self.legacy]:self.assertEqual(http('GET',url+'/health')[0],200)
        status,body=self.post();self.assertEqual((status,body['state'],self.writes()),(200,'CONFIRMED',1))
        self.assertEqual(http('GET',self.api+'/v1/customers/cliente-sintetico/address-requests/'+body['request_id']),(200,body))
    def test_02_ten_replays_one_write(self):
        first=self.post()
        for _ in range(10):self.assertEqual(self.post(),first)
        self.assertEqual(self.writes(),1)
    def test_03_changed_content_conflict(self):
        self.post();changed=copy.deepcopy(ADDRESS);changed['address']['number']='200'
        self.assertEqual(self.post(payload=changed),(409,{'error':'idempotency_conflict'}));self.assertEqual(self.writes(),1)
    def test_04_concurrent_two_instances(self):
        second=self.start('api',provider=self.provider,legacy=self.legacy)
        with ThreadPoolExecutor(max_workers=10) as pool:results=list(pool.map(lambda i:self.post(api=self.api if i%2 else second),range(10)))
        self.assertTrue(all(s in (200,202) for s,_ in results));self.assertEqual(len({b['request_id'] for _,b in results}),1)
        self.assertEqual(self.writes(),1);self.assertEqual(self.post()[1]['state'],'CONFIRMED')
    def test_05_replay_after_api_restart(self):
        first=self.post();server,thread=self.servers.pop();server.shutdown();server.server_close();thread.join()
        self.api=self.start('api',provider=self.provider,legacy=self.legacy)
        self.assertEqual(self.post(),first);self.assertEqual(self.writes(),1)
    def test_06_key_required(self):self.assertEqual(self.post(key='')[0],400);self.assertEqual(self.writes(),0)
    def test_07_invalid_payload(self):self.assertEqual(self.post(payload={'address':{'street':'x'}})[0],400);self.assertEqual(self.writes(),0)
    def test_08_provider_rejection(self):
        body=copy.deepcopy(ADDRESS);body['address']['postal_code']='00000000';first=self.post(payload=body)
        self.assertEqual((first[0],first[1]['state']),(422,'REJECTED'));self.assertEqual(self.post(payload=body),first);self.assertEqual(self.writes(),0)
    def test_09_customer_isolation(self):
        a=self.post();b=self.post(customer='outro-sintetico');self.assertNotEqual(a[1]['request_id'],b[1]['request_id']);self.assertEqual(self.writes(),2)
        self.assertEqual(http('GET',self.api+'/v1/customers/outro-sintetico/address-requests/'+a[1]['request_id'])[0],404)
    def test_10_dependency_outage_pending(self):
        server,thread=self.servers.pop(1);server.shutdown();server.server_close();thread.join()
        first=self.post();self.assertEqual((first[0],first[1]['state']),(202,'PENDING'));self.assertEqual(self.post(),first)
class EvidenceResult(unittest.TextTestResult):
    def startTest(self,test):self.started=time.perf_counter();super().startTest(test)
    def addSuccess(self,test):
        records.append({'test':test.id().split('.')[-1],'result':'PASS','duration_ms':round((time.perf_counter()-self.started)*1000,2)});super().addSuccess(test)
if __name__=='__main__':
    records=[];output=Path('evidencias');output.mkdir(exist_ok=True);stream=io.StringIO();started=datetime.now(timezone.utc).isoformat()
    result=unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=EvidenceResult).run(unittest.defaultTestLoader.loadTestsFromTestCase(Sprint1))
    report={'executed_at_utc':started,'python':platform.python_version(),'platform':platform.system(),'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'passed':len(records),'cases':records,'scope':'Sprint 1 R01 R02 R03; não corresponde à campanha final de 50 execuções'}
    (output/'testes-sprint1.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));(output/'testes-sprint1.txt').write_text(stream.getvalue())
    print(stream.getvalue());print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(0 if result.wasSuccessful() else 1)
