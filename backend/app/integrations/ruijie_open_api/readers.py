"""Read normalization follows manual sections; missing values stay unknown."""
from pydantic import ValidationError
from .client import RuijieApiError
from .models import NetworkGroup,UserGroup,RemoteVoucher,VoucherPage,ClientPresence,ClientPage,UserGroupPage
from app.domain.data_contracts import Pagination


def parse(model,data):
    try:return model.model_validate(data)
    except (ValidationError,TypeError,ValueError):raise RuijieApiError('INCOMPLETE_RESPONSE') from None

class RuijieNetworkGroupReader:
    def __init__(self,client):self.client=client
    def tree(self):
        data=self.client.get('/service/api/group/single/tree',{'depth':'BUILDING'})
        if not isinstance(data.get('groups'),list):raise RuijieApiError('INCOMPLETE_GROUPS')
        return tuple(parse(NetworkGroup,g) for g in data['groups'])
    def verify(self,group_id=8141116,name='BiConnect',region='Asia/Jakarta'):
        def flatten(groups):
            for group in groups:
                yield group
                yield from flatten(group.subGroups)
        matches=[g for g in flatten(self.tree()) if g.groupId==group_id]
        if len(matches)!=1 or matches[0].name!=name or matches[0].timezone!=region:raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
        return matches[0]
    def verify_tenant(self,expected):
        if not expected:raise RuijieApiError('TENANT_NOT_CONFIRMED')
        data=self.client.get('/service/api/org/account/info')
        if str(data.get('defaultTenant',''))!=str(expected):raise RuijieApiError('TENANT_SCOPE_MISMATCH')
        return True

class RuijieUserGroupReader:
    def __init__(self,client,group_id=8141116):self.client=client;self.group_id=group_id
    def collection_page(self,start=0,page_size=100):
        if not 0<=start or not 1<=page_size<=1000:raise RuijieApiError('INVALID_PAGINATION')
        data=self.client.get(f'/service/api/intl/usergroup/list/{self.group_id}',{'pageIndex':start,'pageSize':page_size})
        if not isinstance(data.get('data'),list) or type(data.get('count')) is not int:raise RuijieApiError('INCOMPLETE_USER_GROUPS')
        groups=tuple(parse(UserGroup,g) for g in data['data'])
        if len({g.id for g in groups})!=len(groups):raise RuijieApiError('DUPLICATE_USER_GROUP')
        return UserGroupPage(items=list(groups),pagination=parse(Pagination,{'start':start,'page_size':page_size,'returned_count':len(groups),'total_count':data['count']}))
    def page(self,start=0,page_size=100):
        result=self.collection_page(start,page_size)
        return tuple(result.items),result.pagination.total_count

class RuijieVoucherReader:
    def __init__(self,client,group_id=8141116):self.client=client;self.group_id=group_id
    def page(self,start=0,page_size=100):
        if start<0 or not 1<=page_size<=200:raise RuijieApiError('INVALID_PAGINATION')
        data=self.client.get(f'/service/api/open/auth/voucher/getList/{self.group_id}',{'start':start,'pageSize':page_size})
        nested=data.get('voucherData')
        if not isinstance(nested,dict) or nested.get('code')!=0 or not isinstance(nested.get('list'),list):raise RuijieApiError('INCOMPLETE_VOUCHERS')
        page=parse(VoucherPage,{'count':nested.get('count'),'items':nested['list']})
        if len({v.uuid for v in page.items})!=len(page.items):raise RuijieApiError('DUPLICATE_VOUCHER_UUID')
        page.pagination=parse(Pagination,{'start':start,'page_size':page_size,'returned_count':len(page.items),'total_count':page.count})
        return page
    def all(self,page_size=100,max_pages=10):
        items=[];seen=set();start=0
        for _ in range(max_pages):
            page=self.page(start,page_size)
            for voucher in page.items:
                if voucher.uuid in seen:raise RuijieApiError('DUPLICATE_VOUCHER_UUID')
                seen.add(voucher.uuid);items.append(voucher)
            if len(items)==page.count:return tuple(items)
            if not page.items or len(items)>page.count:raise RuijieApiError('INCONSISTENT_PAGINATION')
            start+=len(page.items)
        raise RuijieApiError('PAGINATION_LIMIT')

class RuijieSessionReader:
    """Client presence only. No documented voucher UUID/session ownership linkage."""
    def __init__(self,client):self.client=client
    def current_page(self,group_id=8141116,page_index=0,page_size=20):
        if group_id!=8141116:raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
        if page_index<0 or not 1<=page_size<=200:raise RuijieApiError('INVALID_PAGINATION')
        data=self.client.get('/service/api/open/v1/dev/user/current-user',{'group_id':[str(group_id)],'page_index':[str(page_index)],'page_size':page_size})
        if not isinstance(data.get('list'),list):raise RuijieApiError('INCOMPLETE_CLIENTS')
        items=[parse(ClientPresence,v) for v in data['list']]
        identities=[v.mac.get_secret_value().upper() for v in items if v.mac is not None]
        if len(set(identities))!=len(identities):raise RuijieApiError('DUPLICATE_CLIENT_IDENTITY')
        pagination=parse(Pagination,{'start':page_index*page_size,'page_size':page_size,'returned_count':len(items),'total_count':data.get('totalCount')})
        return ClientPage(items=items,pagination=pagination)
    def current(self,group_id=8141116,page_index=0,page_size=20):
        return tuple(self.current_page(group_id,page_index,page_size).items)
