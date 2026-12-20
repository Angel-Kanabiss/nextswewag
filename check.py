import main as b
from unittest.mock import patch
c=dict(VK_PEER_ID='2000000001',VK_TOKEN='test')
assert '403' in b.classify(403,b'')
assert 'нет читаемой' in b.classify(200,b'<html/>')
assert 'тем: 1' in b.classify(200,b'<rss><channel><item><title>demo</title><link>https://forum.arizona-swag.com/threads/84874/</link></item></channel></rss>')
print('XML and HTTP checks OK')
peer=2000000001
def run(text,user=1,chat=peer):
    b.handle(c,dict(peer_id=chat,from_id=user,text=text,reply_message={'from_id':3}))
people={1:{'is_owner':True},2:{'is_admin':True},3:{},4:{}}
with patch('main.api') as api,patch('main.members',return_value=people),patch('main.say',return_value=1) as say:
    run('.kick id3',4)
    run('.kick id1',2)
    run('.kick [id2|Other]')
    run('.kick id3',1,peer+1)
    run('.invite 7',3)
    assert not api.called
    run('/kick')
    api.assert_called_once_with(c,'messages.removeChatUser',chat_id=1,member_id=3)
    api.return_value={'link':'https://vk.me/join/test'}
    run('.invite [id7|Some One]')
    assert say.call_args_list[-2].args[1]==7
    assert 'vk.me' not in say.call_args.args[2]
    for cmd in ('.help','/ping','.admins','.members','.info','.forum','.id'):
        say.reset_mock()
        run(cmd)
        assert say.call_count==1
    print('VK commands OK')
