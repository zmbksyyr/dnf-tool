"""Compare actual packaged glibc on both native hosts with Windows and Linux calendars."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from product_checks import run, sha256


ZONES = ('system', 'Pacific Standard Time', 'Nepal Standard Time', 'Lord Howe Standard Time', 'disabled-Pacific')
ARCHES = ('i686', 'x86_64')


def timezone_passed(receipt, hosts, reference, year):
    rows = receipt.get('results', [])
    expected = {(arch, zone) for arch in ARCHES for zone in ZONES}
    count = 10 if year == 2026 else 2
    if (receipt.get('passed') is not True or len(rows) != len(expected)
            or {(row.get('arch'), row.get('zone')) for row in rows} != expected
            or reference.get('passed') is not True or len(reference.get('results', [])) != len(ZONES)):
        return False
    refs = {row.get('zone'): row for row in reference['results']}
    if set(refs) != set(ZONES):
        return False
    for row in rows:
        values = row.get('samples', [])
        baseline = refs[row['zone']]
        if (row.get('passed') is not True or row.get('host_sha256') != hosts.get(row['arch'])
                or len(values) != count or len(set(values)) != count
                or not row.get('fixture_sha256') or not row.get('now', '').startswith('NOW ')
                or not row.get('tz', '').startswith('TZ=')
                or baseline.get('tz') != row['tz'] or baseline.get('samples') != values):
            return False
    return True


LINUX_REFERENCE = '''import json,os,platform,sys,time
rows=json.loads(sys.argv[1]); results=[]
for row in rows:
 os.environ['TZ']=row['tz'][3:]; time.tzset()
 samples=[]
 for line in row['samples']:
  label,epoch,expected=line.split(); epoch=int(epoch)
  actual=time.strftime('%Y-%m-%dT%H:%M:%S%z',time.localtime(epoch))
  assert actual==expected,(row['zone'],epoch,actual,expected)
  assert int(time.mktime(time.localtime(epoch)))==epoch
  samples.append('SAMPLE '+str(epoch)+' '+actual)
 results.append({'zone':row['zone'],'tz':row['tz'],'samples':samples})
print(json.dumps({'passed':True,'results':results,'libc':platform.libc_ver(),'platform':platform.platform()}))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    args = parser.parse_args()
    root, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if os.name != 'nt' or not directory.is_relative_to(root/'x/dnf-tool') or directory.exists():
        parser.error('Use Windows and a fresh owned observation directory')
    source = root/'src/dnf-native'
    if subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Use clean native sources and their verified host build')
    build = root/'x/dnf-tool/products/windows/dnf-native-output'
    records = json.loads((build/'build-receipt.json').read_text(encoding='utf-8'))
    hosts = {}
    for record in records:
        arch = record['arch']
        if arch not in ARCHES or arch in hosts or not record.get('sources'):
            raise ValueError('Invalid native host build receipt')
        hosts[arch] = sha256(build/arch/'dnf-host.exe')
        if hosts[arch] != record['output_sha256'] or any(sha256(source/name) != digest for name,digest in record['sources'].items()):
            raise ValueError('Native host or source differs from build receipt')
    if set(hosts) != set(ARCHES):
        raise ValueError('Both actual native hosts are required')
    settings = json.loads((root/'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    env = dict(os.environ, DNF_NATIVE_OUTPUT_ROOT=str(root/'x/dnf-tool'),
               DNF_NATIVE_LOCAL=settings['native_local'], PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
    directory.mkdir(parents=True)
    facts = {'at':datetime.now(timezone.utc).isoformat(),'passed':False,'host_sha256':hosts,
             'native_commit':subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip(),
             'script_sha256':sha256(source/'tests/test_timezone.py'),
             'scope':'Actual i686/x86_64 packaged glibc under native hosts, Windows API and Linux libc with equal explicit TZ; no system settings changed',
             'limits':['Compatibility primitives, not original-game logs/database/client time or complete Windows service acceptance']}
    try:
        win = directory/'windows'
        win.mkdir()
        facts['windows_command'] = run([sys.executable,'-B',str(source/'tests/test_timezone.py'),
                                        '--hosts',str(build),'--output',str(directory/'probe')],source,win,env)
        if facts['windows_command']['returncode'] != 0:
            raise ValueError('Actual native timezone probe failed; see child output')
        receipt = json.loads((directory/'probe/receipt.json').read_text(encoding='utf-8'))
        selected = [row for row in receipt['results'] if row['arch']=='i686']
        linux = directory/'linux'
        linux.mkdir()
        facts['linux_command'] = run(['wsl.exe','-d','dnf-linux','-u','root','--','python3','-B','-c',
                                      LINUX_REFERENCE,json.dumps(selected)],source,linux,env)
        if facts['linux_command']['returncode'] != 0:
            raise ValueError('Linux calendar comparison failed; see child output')
        reference = json.loads((linux/'child.stdout.txt').read_text(encoding='utf-8'))
        facts.update(results=receipt['results'],linux_reference=reference,
                     passed=timezone_passed(receipt,hosts,reference,datetime.now().year))
    except (OSError, ValueError, KeyError, TypeError) as error:
        facts['error'] = str(error)
    facts['finished_at'] = datetime.now(timezone.utc).isoformat()
    (directory/'facts.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':facts['passed'],'facts':str(directory/'facts.json'),'error':facts.get('error')}))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
