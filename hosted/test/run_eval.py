"""Run live/test/phone_eval.py, unchanged, against the hosted app instead of the Mac's.   usage: SC_URL=... python3 hosted/test/run_eval.py <the same arguments>"""
import os, runpy, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); T = f'{HERE}/../../live/test'; sys.path[:0] = [HERE, T]
import hosted_client
shim = types.ModuleType('phone_client'); shim.PhoneClient = hosted_client.HostedClient; shim.DIR = HERE; sys.modules['phone_client'] = shim
sys.argv[0] = f'{T}/phone_eval.py'; runpy.run_path(sys.argv[0], run_name='__main__')
