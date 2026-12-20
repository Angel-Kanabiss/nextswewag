import os, re, sqlite3, time, sys, json, hashlib
from pathlib import Path
from urllib.parse import urlencode, unquote
from urllib.request import urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent
BASE = 'https://forum.arizona-swag.com/threads/'
def log(*args):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *args, flush=True)

def config():
    file = ROOT / '.env'
    if file.exists():
        for line in file.read_text('utf-8-sig').splitlines():
            k, sep, v = line.partition('=')
            k, v = k.strip(), v.strip()
            if sep and k in 'VK_TOKEN VK_PEER_ID DATA_DIR VK_GROUP_ID'.split() and not os.getenv(k):
                if len(v)>1 and v[0]==v[-1] and v[0] in ('"',"'"):
                    v=v[1:-1]
                os.environ[k]=v
    required='VK_TOKEN VK_PEER_ID'.split()
    missing=[k for k in required if not os.getenv(k,'').strip()]
    if missing:
        sys.exit('Заполните переменные: '+', '.join(missing))
    c=dict(os.environ)
    if not c['VK_PEER_ID'].isdigit() or int(c['VK_PEER_ID'])<=2000000000:
        sys.exit('Проверьте VK_PEER_ID')
    return c

link=re.compile(r'https?://forum\.arizona-swag\.com/(?:index\.php\?)?threads/(?:[^/\s"<>?#]*\.)?([1-9]\d{0,15})(?=[/\s"<>?#\x27]|$)',re.I)
import xml.etree.ElementTree as ET
from urllib.request import Request
from urllib.parse import urljoin

FEED='https://forum.arizona-swag.com/forums/22/index.rss'
STATUS='выполняется тест'

def parse(raw):
    if len(raw)>4194304 or b'<!DOCTYPE' in raw.upper() or b'\x00' in raw:
        raise ValueError('формат')
    root=ET.fromstring(raw)
    if root.tag!='rss' or root.find('channel') is None:
        raise ValueError('нет RSS')
    entries=root.findall('./channel/item')
    rows={}
    for entry in entries:
        for field in ('link','guid'):
            href=urljoin(FEED,(entry.findtext(field) or '').strip())
            match=link.match(href)
            if match:
                title=' '.join((entry.findtext('title') or 'Новая тема').split())
                rows[int(match[1])]=title[:300].translate(str.maketrans('@[]*','＠［］＊'))
                break
    if entries and not rows:
        raise ValueError('нет ссылок')
    return rows

def classify(code,body):
    if code != 200:
        return f'HTTP {code}. Проверка остановлена.'
    if b'mitelis.net/new/403' in body.lower():
        return 'Получена страница ограничения доступа. Проверка остановлена.'
    try:
        count=len(parse(body))
    except (ValueError,ET.ParseError):
        return 'HTTP 200, но нет читаемой RSS-ленты.'
    return f'HTTP 200. RSS прочитана, тем: {count}. Тест завершён.'

def probe():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        try:
            page=browser.new_page(java_script_enabled=False,service_workers='block',
                                  user_agent='TripllcateRSS/3.1 (automated feed check)')
            def route(r):
                if r.request.url==FEED and r.request.is_navigation_request() and not r.request.redirected_from:
                    r.continue_()
                else:
                    r.abort()
            page.route('**/*',route)
            response=page.goto(FEED,wait_until='commit',timeout=20000)
            if response is None:
                return 'Нет ответа.'
            code=response.status
            if code!=200:
                return classify(code,b'')
            if response.headers.get('content-type','').lower().startswith('text/html'):
                return 'HTTP 200, получен HTML вместо RSS. Тест остановлен.'
            return classify(code,response.body())
        finally:
            browser.close()

def worker():
    import subprocess
    global STATUS
    log('[Chromium] Однократная проверка ленты №22')
    env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','LANG','PLAYWRIGHT_BROWSERS_PATH','LD_LIBRARY_PATH','TMPDIR')}
    try:
        result=subprocess.run([sys.executable,'-B',str(ROOT/'main.py'),'--probe'],
                              capture_output=True,text=True,env=env,timeout=50)
        STATUS=result.stdout.strip()[-300:] if result.returncode==0 else 'Ошибка запуска процесса Chromium.'
    except subprocess.TimeoutExpired:
        STATUS='Превышено время проверки.'
    except OSError:
        STATUS='Не удалось запустить процесс.'
    log('[Chromium]',STATUS)

import threading, secrets
from urllib.parse import urlsplit
START=time.monotonic()
HELP="""Arizona SWAG | Команды беседы
.help — список команд
/ping — время ответа API ВК
.id — ID участника и беседы
.info — информация о боте
.forum — раздел №22
.admins — администраторы беседы
.members — количество участников

Для администрации
.invite id123 — отправить приглашение в личку
.kick id123 — исключить участника

Можно ответить на сообщение командой без ID или указать упоминание. Работают точки и слеши."""

class VKError(Exception):
    pass

def api(c,method,**kw):
    data=urlencode(dict(kw,access_token=c['VK_TOKEN'],v='5.199')).encode()
    with urlopen('https://api.vk.com/method/'+method,data,timeout=12) as res:
        obj=json.load(res)
    if 'error' in obj:
        raise VKError(obj['error'].get('error_code',0))
    return obj['response']

def say(c,peer,text):
    return api(c,'messages.send',peer_id=peer,message=text,random_id=secrets.randbelow(2147483646)+1,dont_parse_links=1)

def target(arg,msg):
    if not arg:
        return int((msg.get('reply_message') or {}).get('from_id',0))
    match=re.fullmatch(r'(?:\[id(\d+)\|[^\]]+\]|(?:(?:https?://)?(?:www\.)?vk\.(?:com|ru)/)?@?(?:id)?(\d+)/?)',arg,re.I)
    return int(match[1] or match[2]) if match else 0

def members(c,peer):
    result=api(c,'messages.getConversationMembers',peer_id=peer)
    return {int(i['member_id']):i for i in result['items']}

def admin(i):
    return bool(i.get('is_owner') or i.get('is_admin'))

def handle(c,msg):
    peer=int(c['VK_PEER_ID'])
    uid=msg.get('from_id',0)
    if msg.get('peer_id')!=peer or uid<=0 or msg.get('out'):return
    text=(msg.get('text') or '').strip()
    if not text.startswith(('.','/')):return
    parts=text[1:].split(None,1)
    if not parts:return
    cmd=parts[0].lower()
    arg=parts[1].strip() if len(parts)>1 else ''
    if cmd not in ('help','ping','id','info','forum','admins','members','invite','kick'):return
    def reply(s):return say(c,peer,s)
    if cmd=='help':return reply(HELP)
    if cmd=='forum':return reply('Arizona SWAG | https://forum.arizona-swag.com/forums/22/')
    if cmd=='info':return reply(f'SWAG 3.1 TEST | В сети {int(time.monotonic()-START)} с.\nRSS: {STATUS}')
    if cmd=='id':return reply(f'ID: {target(arg,msg) or uid}\nБеседа: {peer}')
    t=time.monotonic()
    people=members(c,peer)
    if cmd=='ping':return reply(f'Pong! ВК ответил за {round((time.monotonic()-t)*1000)} мс.')
    if cmd=='members':return reply(f'Участников с учётом сообществ: {len(people)}')
    if cmd=='admins':return reply('Администрация ВК\n'+'\n'.join(f'vk.com/id{k}' for k,v in people.items() if k>0 and admin(v))[:3700])
    if not admin(people.get(uid,{})):return reply('Команда доступна только администрации беседы.')
    who=target(arg,msg)
    if who<=0:return reply(f'Укажи .{cmd} id123 или ответь командой на сообщение.')
    if cmd=='kick':
        if who not in people:return reply('Участника нет в беседе.')
        if who==uid or admin(people[who]):return reply('Себя и администрацию исключать нельзя.')
        if people[who].get('can_kick') is False:return reply('ВК не разрешает боту исключить этого участника.')
        if api(c,'messages.removeChatUser',chat_id=peer-2000000000,member_id=who):
            return reply(f'Участник id{who} исключён.')
        return reply('ВК не подтвердил исключение.')
    if who in people:return reply('Этот человек уже в беседе.')
    link=api(c,'messages.getInviteLink',peer_id=peer,reset=0)['link']
    if not link:return reply('Ссылка недоступна. Проверь настройки приглашений.')
    try:
        sent=say(c,who,'Администрация Arizona SWAG приглашает тебя в беседу.\n'+link)
    except VKError as e:
        return reply(f'Приглашение не отправлено. Ошибка ВК {e}. Проверь, разрешил ли id{who} сообщения сообщества.')
    return reply(f'Приглашение отправлено в ЛС id{who}.' if sent else 'ВК не подтвердил отправку.')

def commands(c):
    gid=c.get('VK_GROUP_ID','').strip()
    while True:
        try:
            if not gid:
                result=api(c,'groups.getById')
                gid=str((result['groups'] if isinstance(result,dict) else result)[0]['id'])
            lp=api(c,'groups.getLongPollServer',group_id=gid)
            server=lp['server']
            if urlsplit(server).scheme!='https':raise ValueError()
            ts=lp['ts']
            log('[ВК] Long Poll подключён. Жду .help')
            while True:
                data=urlencode(dict(act='a_check',key=lp['key'],ts=ts,wait=25))
                with urlopen(server+('&' if '?' in server else '?')+data,timeout=35) as res:
                    result=json.load(res)
                if result.get('failed')==1:
                    ts=result['ts']
                    continue
                if result.get('failed'):
                    time.sleep(3)
                    break
                ts=result['ts']
                for event in result.get('updates',[]):
                    if event.get('type')!='message_new' or str(event.get('group_id'))!=gid:continue
                    obj=event['object']
                    msg=obj.get('message',obj)
                    try:handle(c,msg)
                    except VKError as e:
                        log('[ВК] Ошибка команды',e)
                        try:say(c,c['VK_PEER_ID'],f'Ошибка ВК {e}. Проверь права сообщества в беседе.')
                        except Exception:pass
                    except Exception as e:log('[Команды]',type(e).__name__)
        except Exception as e:
            log('[Long Poll]',str(e) if isinstance(e,VKError) else type(e).__name__,'Проверь VK_GROUP_ID, токен и настройки Long Poll. Повтор через 15 с.')
            time.sleep(15)

def run():
    c=config()
    log('Arizona SWAG 3.1 TEST | Команды ВК')
    threading.Thread(target=worker,daemon=True).start()
    commands(c)


if __name__=='__main__':
    if '--probe' in sys.argv:
        try:
            print(probe())
        except ImportError:
            print('Playwright отсутствует. Проверьте Dockerfile.')
        except Exception as exc:
            detail=str(exc).lower()
            if 'executable doesn' in detail:
                print('Chromium отсутствует. Проверьте образ и версию Playwright.')
            elif 'err_aborted' in detail:
                print('Навигация прервана. Возможна загрузка файла или перенаправление.')
            else:
                print('Сбой браузера или сети:',type(exc).__name__)
        sys.exit(0)
    try: run()
    except KeyboardInterrupt: pass
