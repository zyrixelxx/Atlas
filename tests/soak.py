"""Exercise the request pipeline for a configurable interval in a fresh profile."""
import os
import sys
import tempfile
import time
from pathlib import Path


def main(duration):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["ASSISTANT_DATA"] = tmp
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        import psutil
        from app.api import Api
        from core.log import log
        log.disabled=True
        a=Api()
        a._cfg["voice_enabled"]=False
        a._cfg["sounds"]=False
        proc=psutil.Process()
        start=time.monotonic()
        samples=[]
        i=0
        while time.monotonic()-start < duration:
            a.send(["Сколько дней до нового года", "5+8", "25% от 200", "какой день завтра"][i%4])
            t=a._cancel
            deadline=time.monotonic()+5
            while t.status in ("queued","running"):
                if time.monotonic()>deadline:
                    raise TimeoutError(t.status)
                time.sleep(.005)
            assert t.status=="success",t.result
            i+=1
            if i%100==0:
                samples.append(round(proc.memory_info().rss/2**20,1))
            time.sleep(.02)
        with a._tasks.serial:
            assert len(a._agent.history)==60
            with a._memory.db() as db:
                assert db.execute("SELECT count(*) FROM messages").fetchone()[0]==2*i
                assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        print("requests",i,"seconds",round(time.monotonic()-start),"RSS MiB start/end/max",samples[0],samples[-1],max(samples))
        a._speaker.close()
        for handler in log.handlers:
            handler.close()


if __name__=="__main__":
    main(float(sys.argv[1]) if len(sys.argv)>1 else 120)
