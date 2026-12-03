"""Verify seat isolation and exact agreement against the live local clinical API."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from math import isclose
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app

LABELS = ("supports", "needs_evidence", "dispute", "uncertain")


def kappa(reference_a,reference_b):
    assert len(reference_a) == len(reference_b)
    pairs = Counter(zip(reference_a, reference_b))
    n=sum(pairs.values())
    observed=sum(pairs[label,label] for label in LABELS)
    chance=sum(sum(pairs[row,label] for row in LABELS)*sum(pairs[label,col] for col in LABELS) for label in LABELS)
    numerator=n*observed-chance
    denominator=n*n-chance
    return pairs,Fraction(observed,n),Fraction(chance,n*n),Fraction(numerator,denominator) if denominator else None


def verify_hidden(view,allowed=(),denied=()):
    text=json.dumps(view,ensure_ascii=False)
    for value in allowed:
        assert value in text, ("expected an owned or revealed review",value)
    for value in denied:
        assert value not in text, ("review visible to wrong seat",value)


def focused(payload):
    return json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def verify(port):
    root = "/api/adjudication"

    def request(path, body=None, *, query=None, expected=200):
        if query:
            path += "?" + urlencode(query)
        connection = HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            if body is None:
                connection.request("GET", path)
            else:
                payload = json.dumps(body, ensure_ascii=False).encode()
                connection.request("POST", path, body=payload, headers={"Content-Type": "application/json"})
            reply = connection.getresponse()
            data = reply.read()
            assert reply.status == expected, (path, reply.status, expected)
            return json.loads(data)
        finally:
            connection.close()

    def concurrent(operations):
        with ThreadPoolExecutor(max_workers=len(operations)) as pool:
            return list(pool.map(lambda operation: operation(), operations))

    def view(token):
        return request(root+"/read",{"token":token})

    def operation(action,token,votes=None,revision=1,expected=200):
        return request(root+"/"+action,{"token":token,"revision":revision,"votes":votes},expected=expected)

    def make_assignments(items, labels, seat):
        assert len(items) == len(labels)
        return [{"id":item["id"],"label":label,"note":f"{seat}-PRIVATE-{index:02d}"}
                for index,(item,label) in enumerate(zip(items, labels),1)]

    def compare(metrics,votes_a,votes_b,reason=None):
        labels_a,labels_b=[[vote["label"] for vote in votes] for votes in (votes_a,votes_b)]
        exact,observed,expected,value=kappa(labels_a,labels_b)
        assert all(metrics["matrix"][a][b]==exact[a,b] for a in LABELS for b in LABELS)
        assert metrics["paired"]==len(votes_a)
        assert metrics["matches"]+metrics["disagreements"]==len(votes_a)
        assert metrics["uncertain_pairs"]==sum("uncertain" in pair for pair in zip(labels_a,labels_b))
        for key,number in (("observed",observed),("expected",expected)):
            assert isclose(metrics[key],float(number),abs_tol=1e-12)
        assert metrics["kappa_reason"]==reason
        if reason:
            assert metrics["kappa"] is None
        else:
            assert isclose(metrics["kappa"],float(value),abs_tol=1e-12)
        return value

    request(root+"/read",query={"token":"ADJ-"+"X"*32},expected=404)
    operation("read", "ADJ-"+"X"*32, expected=401)
    operation("export",None,expected=401)
    initial=request(root+"/demo",{},expected=201)
    tokens=initial["tokens"]
    assert set(tokens)=={"a","b","lead"} and len(set(tokens.values()))==3
    a,b,lead=(tokens[role] for role in ("a","b","lead"))
    desk_a,desk_b,desk_lead=map(view,(a,b,lead))
    items=desk_a["snapshot"]["items"]
    assert len(items)==7 and desk_a["snapshot"]==desk_b["snapshot"]==desk_lead["snapshot"]
    assert all(desk["revision"]==1 for desk in (desk_a,desk_b,desk_lead))
    assert desk_lead["state"]=="waiting" and "reviewers" not in desk_lead and "agreement" not in desk_lead
    assert "teaching" not in desk_lead or not desk_lead["teaching"]
    assert all(desk["own"] is None and "reviewers" not in desk and "agreement" not in desk for desk in (desk_a,desk_b))
    a_labels=["supports","dispute","supports","needs_evidence","uncertain","supports","uncertain"]
    b_labels=["supports","needs_evidence","supports","needs_evidence","dispute","supports","needs_evidence"]
    a_votes=make_assignments(items,a_labels,"A")
    b_votes=make_assignments(items,b_labels,"B")
    arbiter=make_assignments(items,["uncertain"]*len(items),"LEAD")
    operation("finalize",a,arbiter,expected=401)
    operation("submit",lead,arbiter,expected=401)
    operation("export",a,expected=401)
    operation("export",lead,expected=409)
    operation("finalize",lead,arbiter,expected=409)
    operation("submit",a,a_votes[:-1],expected=400)
    operation("submit",a,[*a_votes[:-1],a_votes[0]],expected=400)
    operation("submit",a,[{**a_votes[0],"label":"unrecognized"},*a_votes[1:]],expected=400)
    operation("submit",a,a_votes,revision=True,expected=409)
    a_done=operation("submit",a,list(reversed(a_votes)))
    assert a_done["revision"]==2 and a_done["own"]["votes"]==a_votes
    assert not a_done.get("teaching")
    verify_hidden(a_done,allowed=[a_votes[0]["note"]],denied=[b_votes[0]["note"],arbiter[0]["note"],*tokens.values()])
    verify_hidden(view(b),denied=[a_votes[0]["note"],*tokens.values()])
    waiting=view(lead)
    assert waiting["state"]=="waiting" and waiting["own"] is None
    verify_hidden(waiting,denied=[a_votes[0]["note"],*tokens.values()])
    operation("finalize",lead,arbiter,expected=409)
    assert operation("submit",a,a_votes)==a_done
    operation("submit",a,[{**a_votes[0],"note":"A-CHANGED-PRIVATE"},*a_votes[1:]],expected=409)
    repeated=concurrent([lambda:operation("submit",b,b_votes)]*3)
    assert all(entry==repeated[0] for entry in repeated)
    assert repeated[0]["revision"]==2 and repeated[0]["own"]["votes"]==b_votes
    pending=view(lead)
    assert pending["state"]=="adjudicate" and pending["reviewers"]["a"]["votes"]==a_votes and pending["reviewers"]["b"]["votes"]==b_votes
    value=compare(pending["agreement"],a_votes,b_votes)
    assert value==Fraction(5,12)
    operation("finalize",lead,[{**arbiter[0],"note":""},*arbiter[1:]],expected=400)
    finalized=operation("finalize",lead,arbiter)
    assert finalized["state"]=="sealed" and finalized["own"]["votes"]==arbiter
    assert finalized["agreement"]==pending["agreement"]
    assert operation("finalize",lead,arbiter)==finalized
    out=operation("export",lead)
    assert out==operation("export",lead)
    assert sha256(focused({k:v for k,v in out.items() if k!="digest"}).encode()).hexdigest()==out["digest"]
    assert out["adjudicated"]["votes"]==arbiter and out["agreement"]==pending["agreement"]
    for desk,own,denied in ((view(a),a_votes,b_votes),(view(b),b_votes,a_votes)):
        assert set(desk).isdisjoint({"reviewers","agreement","adjudicated"})
        verify_hidden(desk,allowed=[v["note"] for v in own],denied=[v["note"] for v in denied+arbiter]+list(tokens.values()))
    verify_hidden(request(root),denied=[v["note"] for v in a_votes+b_votes+arbiter]+list(tokens.values()))

    src=desk_a["snapshot"]
    scope={role:src[role]["key"] for role in ("before","after")}
    src_request={**scope,"digest":src["comparison_digest"],"selected":[{k:item[k] for k in ("case_id","rule_id")} for item in items]}
    request(root+"/create",{**src_request,"digest":"0"*64},expected=409)
    request(root+"/create",{**src_request,"selected":[src_request["selected"][0]]*2},expected=400)
    request(root+"/create",{**src_request,"selected":[{"case_id":"SYN-ABSENT","rule_id":"F-NOTAVAILABLE"}]},expected=400)
    extra=[(4,["supports"]*4,["supports"]*4,"insufficient"),
           (6,["supports"]*6,["supports"]*6,"degenerate"),
           (6,["supports","dispute"]*3,["dispute","supports"]*3,None)]
    for count,left,right,reason in extra:
        packet=request(root+"/create",{**src_request,"selected":src_request["selected"][:count]},expected=201)
        ua,ub,judge=[packet["tokens"][role] for role in ("a","b","lead")]
        new_view=view(ua)
        assert new_view["key"] != initial["key"] and not new_view.get("teaching")
        next_a=make_assignments(new_view["snapshot"]["items"],left,"NEXT-A")
        next_b=make_assignments(new_view["snapshot"]["items"],right,"NEXT-B")
        concurrent([lambda:operation("submit",ua,next_a),lambda:operation("submit",ub,next_b)])
        r=compare(view(judge)["agreement"],next_a,next_b,reason)
        if not reason:
            assert r==-1

    demo_id = int(initial["key"].split("-", 1)[1])
    with app.database() as con:
        assert con.execute("SELECT COUNT(*) FROM adjudication_ballots WHERE session_id=?", (demo_id,)).fetchone()[0] == 3
        hashes = [row[0] for row in con.execute(
            "SELECT token_hash FROM adjudication_seats WHERE session_id=?", (demo_id,))]
        assert set(hashes) == {sha256(token.encode("ascii")).hexdigest() for token in tokens.values()}
        con.execute("UPDATE adjudication_ballots SET votes='[]' WHERE session_id=? AND role='a'", (demo_id,))
    operation("export",lead,expected=409)
    assert request("/api/intake/compare",query=scope)["digest"]==src["comparison_digest"]
    print("Verified seven blinded paired decisions, κ=5/12 before arbitration, small n and degenerate nulls, κ=-1 inverse, token/reviewer isolation, idempotent and concurrent votes, frozen evidence hash and corruption rejection.")


if __name__=="__main__":
    with TemporaryDirectory(prefix="blind-review-") as temp:
        app.DATABASE=Path(temp)/"adjudication-oracle.sqlite3"
        app.init_db()
        with ThreadingHTTPServer(("127.0.0.1",0),app.Handler) as server:
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                verify(server.server_port)
            finally:
                server.shutdown()
                worker.join()
