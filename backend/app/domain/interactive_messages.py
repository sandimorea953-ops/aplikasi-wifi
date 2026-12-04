"""Native Chat API wire contracts; conservative list total <=10, no LIVE claims."""
from typing import Annotated, Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True,hide_input_in_errors=True)
class Body(Strict):text:str=Field(min_length=1,max_length=1024)
class Caption(Strict):text:str=Field(min_length=1,max_length=60)
class Header(Caption):type:Literal['text']='text'
class Row(Strict):
    id:str=Field(min_length=1,max_length=200)
    title:str=Field(min_length=1,max_length=24)
    description:str|None=Field(default=None,max_length=72)
class Section(Strict):
    title:str=Field(min_length=1,max_length=24)
    rows:list[Row]=Field(min_length=1,max_length=10)
class ListAction(Strict):
    button:str=Field(min_length=1,max_length=20)
    sections:list[Section]=Field(min_length=1,max_length=10)
    @model_validator(mode='after')
    def total_and_ids(self):
        rows=[r for s in self.sections for r in s.rows]
        if len(rows)>10 or len({r.id for r in rows})!=len(rows):raise ValueError('List total/IDs invalid')
        return self
class Reply(Strict):
    id:str=Field(min_length=1,max_length=256)
    title:str=Field(min_length=1,max_length=20)
class ReplyButton(Strict):
    type:Literal['reply']='reply'
    reply:Reply
class ButtonAction(Strict):
    buttons:list[ReplyButton]=Field(min_length=1,max_length=3)
    @model_validator(mode='after')
    def ids(self):
        if len({b.reply.id for b in self.buttons})!=len(self.buttons):raise ValueError('Duplicate button IDs')
        return self
class CTAParameters(Strict):
    display_text:str=Field(min_length=1,max_length=20)
    url:str=Field(min_length=1,max_length=2048)
    @model_validator(mode='after')
    def safe_url(self):
        u=urlsplit(self.url)
        if u.scheme!='https' or not u.netloc or u.username or u.password:raise ValueError('HTTPS URL required')
        return self
class CTAAction(Strict):
    name:Literal['cta_url']='cta_url'
    parameters:CTAParameters
class BaseInteractive(Strict):
    body:Body
    header:Header|None=None
    footer:Caption|None=None
class ListMessage(BaseInteractive):
    type:Literal['list']='list'
    action:ListAction
class ButtonMessage(BaseInteractive):
    type:Literal['button']='button'
    action:ButtonAction
class CTAMessage(BaseInteractive):
    type:Literal['cta_url']='cta_url'
    action:CTAAction
from pydantic import TypeAdapter
Interactive=Annotated[ListMessage|ButtonMessage|CTAMessage,Field(discriminator='type')]
WIRE=TypeAdapter(Interactive)
class ViewResponse(Strict):
    mode:Literal['MOCK']
    native_live_verified:Literal[False]
    context_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    phase:str=Field(min_length=1,max_length=32)
    interactive:Interactive
    expires_at:str=Field(min_length=1,max_length=64)
    fallback_text:str=Field(min_length=1,max_length=4096)

def validate_wire(payload):return WIRE.validate_python(payload).model_dump(exclude_none=True)

def _attach_header_footer_and_validate(
    msg: dict,
    header: str | None,
    footer: str | None,
) -> dict:
    if header:
        msg['header'] = {'type': 'text', 'text': header}
    if footer:
        msg['footer'] = {'text': footer}
    return validate_wire(msg)


def list_message(
    body: str,
    rows: list[dict],
    button: str = 'Lihat Menu',
    header: str | None = 'BiConnect WiFi',
    section_title: str = 'Layanan BiConnect',
    footer: str | None = None,
):
    msg: dict = {
        'type': 'list',
        'body': {'text': body},
        'action': {
            'button': button,
            'sections': [{'title': section_title, 'rows': rows}],
        },
    }
    return _attach_header_footer_and_validate(msg, header, footer)


def grouped_list_message(
    body: str,
    sections: list[dict],
    button: str = 'Lihat Menu',
    header: str | None = 'BiConnect WiFi',
    footer: str | None = None,
):
    """Validates and builds a multi-section interactive list payload (max 10 rows total)."""
    msg: dict = {
        'type': 'list',
        'body': {'text': body},
        'action': {
            'button': button,
            'sections': sections,
        },
    }
    return _attach_header_footer_and_validate(msg, header, footer)


def buttons_message(
    body: str,
    buttons: list[tuple[str, str] | dict],
    header: str | None = None,
    footer: str | None = None,
):
    formatted_buttons = []
    for item in buttons:
        if isinstance(item, tuple):
            identifier, title = item
            formatted_buttons.append({'type': 'reply', 'reply': {'id': identifier, 'title': title}})
        elif isinstance(item, dict):
            formatted_buttons.append(item)
    msg: dict = {
        'type': 'button',
        'body': {'text': body},
        'action': {'buttons': formatted_buttons},
    }
    return _attach_header_footer_and_validate(msg, header, footer)
