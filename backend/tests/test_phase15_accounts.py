"""Cloud account routes and browser retrieval contract. Remote services mocked."""
import base64
import unittest
from unittest.mock import patch
from uuid import UUID
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app.cloud_main import create_app,Settings
from app.services import cloud_accounts as ca
from test_phase14_cloud import archive, ZIP_HEADERS

ORIGIN='http://testserver'
H={'Origin':ORIGIN}
A='aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa'
B='bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb'
S='cccccccc-cccc-4ccc-cccc-cccccccccccc'
ROOT='/api/cloud/account'
CFG=ca.Config('https://abcdefghijklmnopqrst.supabase.co','sb_publishable_fake','sb_secret_fake')

class AccountEndpoints(unittest.TestCase):
    def setUp(self):
        self.config=patch.object(ca.Config,'from_env',return_value=CFG)
        self.config.start();self.addCleanup(self.config.stop)
        self.app=create_app(Settings(ORIGIN,secure_cookie=False))
        self.a=TestClient(self.app);self.a.__enter__();self.addCleanup(self.a.__exit__,None,None,None)
        self.b=TestClient(self.app);self.addCleanup(self.b.close)
        self.start(self.a);self.start(self.b)
    def start(self,c):self.assertEqual(c.post('/api/cloud/session',json={},headers=H).status_code,201)
    def login(self,c,uid):
        with patch.object(ca,'login',return_value=('token-'+uid,uid)):
            r=c.post(ROOT+'/login',json={'email':'test@example.com','password':'not-a-real-password'},headers=H)
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json(),{'signed_in':True})
    def test_account_separation_and_no_shared_credentials(self):
        self.assertEqual(self.a.get(ROOT+'/copies').status_code,403)
        self.login(self.a,A);self.login(self.b,B)
        self.assertFalse(self.a.get('/api/cloud/ai/status').json()['signed_in'])
        with patch.object(ca,'identity',side_effect=lambda cfg,token:token.removeprefix('token-')),patch.object(ca,'rpc',side_effect=lambda cfg,uid,action,**args:{'ok':True,'copies':[{'uid':uid}]}):
            self.assertEqual(self.a.get(ROOT+'/copies').json()['copies'],[{'uid':A}])
            self.assertEqual(self.b.get(ROOT+'/copies').json()['copies'],[{'uid':B}])
        self.assertEqual(self.a.post(ROOT+'/login',json={'email':'test@example.com','password':'x'},headers=H).status_code,409)
        self.assertEqual(self.a.delete('/api/cloud/session',headers=H).status_code,204)
        self.assertEqual(self.a.get(ROOT+'/copies').status_code,401)
        self.start(self.a)
        self.assertFalse(self.a.get(ROOT+'/status').json()['signed_in'])
    def test_signup_disabled_origin_and_no_password_echo(self):
        creds={'email':'test@example.com','password':'highly-private-password'}
        r=self.a.post(ROOT+'/signup',json=creds,headers=H);self.assertEqual(r.status_code,403)
        self.assertEqual(self.a.post(ROOT+'/login',json=creds,headers={'Origin':'https://evil.test'}).status_code,403)
        r=self.a.post(ROOT+'/login',json={'email':'broken','password':creds['password'],'wrong':'x'},headers=H)
        self.assertEqual(r.status_code,422);self.assertNotIn(creds['password'],r.text)
    def test_save_restore_delete_and_consent(self):
        self.login(self.a,A);self.login(self.b,B)
        self.saved={}
        def rpc(cfg,uid,action,**args):
            if action=='save':
                self.saved[(uid,S)]=(args['p_name'],args['p_archive']);return {'ok':True,'id':S}
            if (uid,args['p_id']) not in self.saved:raise HTTPException(404,'Not found')
            if action=='get':
                name,data=self.saved[(uid,args['p_id'])];return {'ok':True,'name':name,'archive':data}
            self.saved.pop((uid,args['p_id']));return {'ok':True}
        with patch.object(ca,'identity',side_effect=lambda cfg,token:token.removeprefix('token-')),patch.object(ca,'rpc',side_effect=rpc):
            repo=self.a.post('/api/repositories/upload',content=archive(),headers=ZIP_HEADERS).json()['id']
            self.assertEqual(self.a.post(ROOT+f'/save/{repo}',json={'public_source':False},headers=H).status_code,403)
            self.assertEqual(self.b.post(ROOT+f'/save/{repo}',json={'public_source':True},headers=H).status_code,404)
            self.assertEqual(self.a.post(ROOT+f'/save/{repo}',json={'public_source':True},headers=H).status_code,201)
            self.assertTrue(base64.b64decode(self.saved[(A,S)][1]).startswith(b'PK'))
            self.assertEqual(self.b.post(ROOT+'/restore/'+S,json={'public_source':True},headers=H).status_code,404)
            self.assertEqual(self.b.delete(ROOT+'/copies/'+S,headers=H).status_code,404)
            self.assertEqual(self.a.post(ROOT+'/restore/'+S,json={'public_source':True},headers=H).status_code,201)
            self.assertEqual(self.a.delete(ROOT+'/copies/'+S,headers=H).status_code,204)
            self.assertEqual(len(self.saved),0)
    def test_revoked_identity_denies_and_clears(self):
        self.login(self.a,A)
        with patch.object(ca,'identity',side_effect=HTTPException(403,'Revoked')),patch.object(ca,'rpc') as rpc:
            self.assertEqual(self.a.get(ROOT+'/copies').status_code,403);rpc.assert_not_called()
        self.assertFalse(self.a.get(ROOT+'/status').json()['signed_in'])
    def test_browser_chunks_scoped_snapshot(self):
        rid=self.a.post('/api/cloud/demo',json={},headers=H).json()['id']
        path=f'/api/repositories/{rid}'
        self.assertEqual(self.b.get(path+'/browser-chunks').status_code,404)
        self.assertEqual(self.a.get(path+'/browser-chunks').status_code,409)
        build=self.a.post(path+'/search-index',json={'with_embeddings':False},headers=H).json()
        r=self.a.get(path+'/browser-chunks');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['built_at'],build['built_at'])
        self.assertEqual(len(r.json()['chunks']),build['chunk_count'])
        self.assertNotIn('vector',r.json()['chunks'][0])
        self.assertEqual(self.a.post(path+'/search',json={'query':'service','mode':'hybrid'},headers=H).status_code,403)
    def test_account_login_requires_empty_workspace(self):
        self.a.post('/api/cloud/demo',json={},headers=H)
        with patch.object(ca,'login') as login:
            self.assertEqual(self.a.post(ROOT+'/login',json={'email':'a@example.com','password':'secret'},headers=H).status_code,409);login.assert_not_called()

class AccountProvider(unittest.TestCase):
    def test_modern_config_explicit_opt_in(self):
        import os
        with patch.dict(os.environ,{},clear=True):self.assertIsNone(ca.Config.from_env())
        with patch.dict(os.environ,{'REPOMIND_ACCOUNTS_ENABLED':'1','SUPABASE_URL':CFG.url,'SUPABASE_PUBLISHABLE_KEY':CFG.anon,'SUPABASE_SECRET_KEY':CFG.service},clear=True):
            self.assertFalse(ca.Config.from_env().signup)
    def test_rpc_service_key_not_bearer_and_verified_uid(self):
        with patch.object(ca,'remote',return_value=(200,{'ok':True,'copies':[]})) as remote:
            ca.rpc(CFG,A,'list')
            args=remote.call_args.args;self.assertEqual(args[1],{'apikey':CFG.service});self.assertEqual(args[2],{'p_uid':A,'p_action':'list'})
    def test_identity_confirmed_only(self):
        for data in [{'id':A,'email_confirmed_at':None},{'id':A,'email_confirmed_at':'2026-12-25','is_anonymous':True}]:
            with patch.object(ca,'remote',return_value=(200,data)),self.assertRaises(HTTPException) as e:ca.identity(CFG,'token')
            self.assertEqual(e.exception.status_code,403)
    def test_invalid_archive_and_quota_fail_closed(self):
        with patch.object(ca,'rpc',return_value={'name':'x','archive':'invalid!'}) , self.assertRaises(HTTPException) as e:ca.retrieve(CFG,A,UUID(S))
        self.assertEqual(e.exception.status_code,503)
        with patch.object(ca,'remote',return_value=(200,{'ok':False,'reason':'limit'})),self.assertRaises(HTTPException) as e:ca.rpc(CFG,A,'save')
        self.assertEqual(e.exception.status_code,409)
