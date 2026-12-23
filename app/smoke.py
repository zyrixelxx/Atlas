"""WebView2 smoke check in a disposable profile."""
import time
import traceback


def run(window):
    import faulthandler
    faulthandler.dump_traceback_later(90,exit=True)
    js = window.evaluate_js

    def wait(expression):
        print("Check",expression,flush=True)
        for _ in range(75):
            error = js("document.querySelector('#__err')?.textContent || ''")
            if error:
                raise RuntimeError(error)
            if js(expression):
                return
            time.sleep(.2)
        raise TimeoutError((expression,window.width,js("innerWidth")))

    try:
        wait("!!document.querySelector('#personaChoice')")
        wait("document.querySelectorAll('.welcome button').length===3")
        js("document.querySelector('.welcome button').click()")
        wait("document.querySelector('#input').value.includes('памяти') && !document.querySelector('.msg.user')")
        js("document.querySelector('#input').value=''")
        js("document.querySelector('#voiceToggle').click()")
        wait("document.querySelector('#voiceToggle').getAttribute('aria-pressed')==='true'")
        js("document.querySelector('#voiceToggle').click()")
        wait("document.querySelector('#voiceToggle').getAttribute('aria-pressed')==='false'")
        js("window.lang=l=>{const e=document.querySelector('#uiLanguage');e.value=l;e.dispatchEvent(new Event('change'))};lang('en')")
        wait("document.documentElement.lang==='en' && document.querySelector('#pageTitle').textContent==='Quick start'")
        js("document.querySelector('[data-work=en]').click()")
        wait("document.querySelector('[data-work=en]').getAttribute('aria-pressed')==='true'")
        js("document.querySelector('[data-work=ru]').click()")
        wait("document.querySelector('[data-work=ru]').getAttribute('aria-pressed')==='true'")
        js("document.querySelector('[data-tab=me]').click()")
        wait("!!document.querySelector('[data-menu-lang=ru]')")
        js("document.querySelector('[data-menu-lang=ru]').click()")
        wait("document.querySelector('#pageTitle').textContent==='Общие' && document.querySelector('#uiLanguage').value==='ru'")
        js("document.querySelector('[data-menu-lang=en]').click()")
        wait("document.querySelector('#pageTitle').textContent==='General' && document.querySelector('#uiLanguage').value==='en' && document.querySelector('[data-cfg=language]').value==='ru'")
        js("const q=document.querySelector('#setSearch');q.value='timer';q.dispatchEvent(new Event('input'))")
        wait("document.querySelector('#searchResults')?.textContent.includes('Schedule')")
        js("document.querySelector('#searchResults button').click()")
        wait("document.querySelector('#jobHeading')?.textContent==='New task'")
        js("lang('ru')")
        wait("document.querySelector('#jobHeading')?.textContent==='Новая задача'")
        js("document.querySelector('[data-tab=health]').click()")
        wait("!!document.querySelector('#lexicon')")
        js("document.querySelector('[data-tab=archive]').click()")
        wait("!!document.querySelector('#archiveList')")
        js("window.sel=s=>document.querySelector(s);window.press=s=>sel(s).click();true")
        wait("getComputedStyle(sel('#query')).backgroundColor===getComputedStyle(sel('#newFact')).backgroundColor && getComputedStyle(sel('#query')).backgroundColor!=='rgba(0, 0, 0, 0)'")
        js("press('[data-tab=sched]')")
        wait("!!sel('#jTime')")
        js("press('[data-clock=jTime]');press('[data-hour=\\\"23\\\"]');press('[data-minute=\\\"55\\\"]');press('[data-shift=\\\"1\\\"]');press('[data-apply]')")
        wait("sel('#jTime').value==='23:56'")
        js("press('[data-preset=weekend]');sel('#jCmd').value=':say';sel('#jPhrase').value='Контроль';press('[data-act=jadd]')")
        wait("sel('#jobBox').innerText.includes('23:56') && sel('#jobBox').innerText.includes('Контроль')")
        js("press('#jobBox [data-edit]');sel('#jTime').value='0805';press('[data-act=jadd]')")
        wait("sel('#jobBox').innerText.includes('08:05') && document.querySelectorAll('#jobBox [data-edit]').length===1")
        js("window.confirm=()=>true;press('[data-act=jdel]')")
        wait("!sel('#jobBox [data-edit]')")
        js("press('[data-quick=tomorrow]');sel('#rmTxt').value='Проверка';press('[data-act=radd]')")
        wait("sel('#timerBox').innerText.includes('Проверка')")
        js("press('[data-act=tdel]')")
        wait("!sel('[data-act=tdel]')")
        js("document.querySelector('#btnCloseSettings').click()")
        js("press('#voicePrefs')")
        wait("!!sel('#mictest') || !!sel('[data-act=mictest]')")
        js("press('#btnCloseSettings');press('#history')")
        wait("!!sel('#archiveList')")
        js("press('#btnCloseSettings')")
        js("window.probe=new Avatar(sel('#avatar').cloneNode());probe.w=300;probe.h=300;probe.setStyle('aurora')")
        for state in ('recognizing','executing','speaking','thinking','listening','idle'):
            js(f"probe.setState('{state}');probe.frame(probe.last+120)")
        wait("Number.isFinite(probe.rot) && Number.isFinite(probe.level)")
        # WebView2 may pause requestAnimationFrame in a hidden test window.
        # Inspect projected dots, not just the shared rotation property.
        wait("""(()=>{
            probe.dt=.04;
            const [a,b]=[probe.col.a,probe.col.b];
            for(const face of [false,true]){
                let prev;
                for(const state of ['idle','recognizing','executing','thinking','speaking','listening','idle']){
                    probe.rot+=.05;
                    probe.drawOrb(probe.g,150,150,100,state,.2,a,b,face);
                    if(!probe.buf.every(dot=>dot.every(Number.isFinite)) || probe.buf[0][0]===prev)return false;
                    prev=probe.buf[0][0];
                }
            }
            return true;
        })()""")
        js("probe.destroy()")
        js("document.querySelector('#mini').click()")
        wait("document.body.classList.contains('mini')")
        for _ in range(50):
            if window.width < 600:
                break
            time.sleep(.1)
        assert window.width<600,window.width
        js("document.querySelector('#mini').click()")
        wait("!document.body.classList.contains('mini')")
        for _ in range(50):
            if window.width>600:
                break
            time.sleep(.1)
        assert window.width>600,window.width
        js("window.pywebview.api.send('Сколько дней осталось до Нового года?');true")
        wait("document.body.innerText.includes('01.01.')")
        js("window.pywebview.api.send('Двадцать пять процентов от 80');true")
        wait("document.body.innerText.includes('процентов') && document.querySelector('#btnStop').hidden")
        js("window.pywebview.api.send('загрузка процессора');true")
        wait("!!document.querySelector('.result-card')")
        js("press('#btnSettings');press('[data-tab=performance]')")
        wait("!!sel('[data-cfg=avatar_fps]') && sel('[data-cfg=keep_alive]').options.length===4")
        js("press('[data-tab=about]')")
        wait("sel('#tabContent').innerText.includes('Assistant · ') && !!sel('[data-pref=save]')")
        js("press('[data-tab=look]')")
        wait("!!sel('[data-cfg=wide_chat]')")
        js("press('[data-cfg=wide_chat]')")
        wait("document.body.classList.contains('wide')")
        js("press('#btnCloseSettings');ui.windowHidden(true)")
        wait("document.body.classList.contains('inactive')")
        js("ui.windowHidden(false);press('#quick button');press('#btnSend')")
        wait("sel('#log').innerText.includes('Я умею') && !!sel('.again')")
        js("Array.from(document.querySelectorAll('.edit')).pop().click()")
        wait("sel('#input').value.includes('умеешь')")
        print("WebView2: setup, diagnostics, memory, schedule, compact mode, chat and cards OK")
        run.passed = True
    except Exception:
        traceback.print_exc()
    finally:
        window.destroy()
        faulthandler.cancel_dump_traceback_later()


run.passed = False
