"""Synthetic split-document regression cases. No teacher data or network."""
import pytest

from backend.app.ai import dialogue, focus, leave
from backend.app.ai.clauses import sections
from backend.app.ai.tables import NeedDetail
from backend.app.schemas import Chunk
from scripts.course_setup import prepare, source_file
from test_dialogue import ask, offline


def piece(num, text, **changes):
    data = dict(tenant_id="demo", kb_id="policy", doc_id="schedule", chunk_id=str(num),
                title="模拟制度", location=f"片段 {num}", text=text)
    return Chunk(**{**data, **changes})


def split():
    common = "司龄满 4 年增加 3 天。福利年假与法定年休假合并"
    return [
        piece(1, "第一条 法定年休假\n满 1 年不满 8 年的，年休假 4 天；满 8 年的，年休假 9 天。\n"
                 "第二条 福利年假\n司龄满 1 年增加 1 天；" + common),
        piece(2, common + "使用。\n第三条 其他\n病假须提前 1 天说明。"),
    ]


def test_rule_overlap_keeps_original_links():
    rows = split()
    assert leave.select(rows, 0) == rows[:1]
    assert leave.select(rows, 1) == rows
    question = "工龄9年，司龄4年，年假多少天？"
    answer = leave.summary(leave.parse(question, question), rows)
    assert "12 天" in answer and "[1][2]" in answer
    assert "病假" not in answer


@pytest.mark.parametrize("change", [
    {"tenant_id":"other"}, {"kb_id":"elsewhere"}, {"doc_id":"v2"}, {"location":"片段 4"},
])
def test_no_splicing_across_boundaries(change):
    left, right = split()
    rows = [left, right.model_copy(update=change)]
    assert all(len(refs)==1 for _,refs in sections(rows))
    with pytest.raises(NeedDetail):
        leave.select(rows, 1)


def test_real_conflict_not_deduplicated():
    rows = split()
    other = piece(3, rows[0].text.replace("9 天", "6 天"), doc_id="v2")
    with pytest.raises(NeedDetail):
        leave.select(rows+[other], 0)


@pytest.mark.parametrize("days,role", [(1,"直属主管"),(2,"部门经理"),(3,"部门经理"),
                                        (4,"分管副总"),(10,"分管副总"),(11,"总经理")])
def test_approval_table(days, role):
    overlap = "部门经理审批\n请假 3 天以上至 10 天"
    rows = [piece(1, "审批权限\n请假0.5天至1天 直属主管审批\n请假1天以上至3天 "+overlap),
            piece(2, overlap+" 分管副总审批\n请假10天以上 总经理审批")]
    q = f"请{days}天假谁审批？"
    docs = focus.approval_sources(q, rows)
    assert len(docs)==1 and role in focus.select(q, docs[0].text)
    assert role in focus.excerpt(q, docs[0].text)


def test_ambiguous_approval_is_not_guessed():
    rows = [piece(1,"审批权限\n请假1天至3天 主管审批\n请假2天至4天 经理审批")]
    with pytest.raises(NeedDetail):
        focus.approval_sources("请两天假谁审批", rows)


def test_split_inside_approval_row():
    overlap = "请假 1 天以上至 4 天"
    rows = [piece(1, "审批权限\n"+overlap), piece(2, overlap+" 部门负责人审批")]
    # A complete row in the second chunk is sufficient.
    assert focus.approval_sources("请两天假谁审批",rows) == rows[1:]
    rows = [piece(1,"审批权限\n请假 1 天以上至 4 天 部门负"), piece(2,"以上至 4 天 部门负责人审批")]
    assert focus.approval_sources("请两天假谁审批",rows) == rows
    assert "部门负责人" in focus.joint_approval("请两天假谁审批",rows,0)


@pytest.mark.parametrize("phrase", ["简单点说","说简单点","可以简短一点讲吗","只说重点","简单说一下"])
def test_followup_style(client,phrase):
    a = ask(client,"请两天假谁审批？")
    b = ask(client,"那改成五天呢？",a)
    c = ask(client,"为什么？",b)
    d = ask(client,phrase,c)
    assert dialogue.route(phrase)[0] == "brief"
    assert "分管副总" in d["answer"].splitlines()[0]
    assert d["citations"] == b["citations"]


@pytest.mark.parametrize("q", ["我一年能享受多少假期","一年有多少天假？","我每年能休几天假"])
def test_clarify_then_resume(client,q):
    a=ask(client,q)
    assert not a["citations"] and a["agent"]["outcome"]=="clarify"
    b=ask(client,"年假",a)
    assert "工龄" in b["answer"]
    c=ask(client,"工龄12年，司龄3年",b)
    assert "14 天" in c["answer"]


def test_deadline_focus_and_new_question():
    text="年休假应提前 4 个工作日申请。加班须提前 1 天申请。"
    assert focus.select("年假提前几天申请？",text)=="年休假应提前 4 个工作日申请。"
    assert dialogue.route("简单点说，病假需要哪些材料？")[0]=="question"


def test_no_silent_demo_on_new_install(tmp_path):
    # Supplying a teacher-data directory explicitly selects verified local exports.
    folder=tmp_path/"teacher-data"
    folder.mkdir()
    with pytest.raises(SystemExit):
        prepare(root=tmp_path)
    assert not (tmp_path/".env.course").exists()
    for name in ("ai_rag", "ai_rag_vector"):
        copy=folder/(name+"(1).sql")
        copy.write_text("wrong",encoding="utf8")
        assert source_file(folder,name)==copy
    with pytest.raises(ValueError,match="Unexpected SQL"):
        prepare(root=tmp_path)
    assert not (tmp_path/"data/course/mysql.sql").exists()
