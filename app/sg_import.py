"""Bounded SG sleep migration. Reservations and the fake ledger are disjoint."""
import getpass
import time
from uuid import uuid4

import batch_ledger
import check_global as c
import cloud
from sg_compare import GetOnly, MAX_GETS, compare, identity, old_receipt, prepare


def history(db, selection):
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS attempts(
            id TEXT PRIMARY KEY, content TEXT, pair TEXT, approval TEXT, tx TEXT, state TEXT)''')
        result = {}
        for key, content, pair in db.execute('SELECT id,content,pair FROM attempts'):
            c.require(pair == selection.fingerprint, 'BATCH_SCOPE')
            result[key] = content
        return result


def approve(plans, selection):
    print('Đích Singapore sgp2 • chỉ phiên ngủ UTC+7 • từ', c.day(plans[0]['b']),
          'đến', c.day(plans[-1]['b']), '• tối đa', len(plans), 'phiên')
    print('Loại trừ',selection.total-len(plans),'ứng viên, gồm',selection.missing,
          'thiếu bằng chứng múi giờ. Không có cách hoàn tác đã kiểm chứng.')
    phrase = 'NHAP '+str(len(plans))
    c.require(input('Gõ '+phrase+' để ghi thật, Enter để dừng: ').strip() == phrase, 'CANCELLED')
    return c.m.digest(c.m.canonical(['sgp2','sleep',selection.fingerprint,
                                    [(identity(p),p['content']) for p in plans]]))


def transfer(plans, selection, api, db, log):
    approval = approve(plans, selection)
    client = uuid4().hex
    for i, plan in enumerate(plans,1):
        key = identity(plan)
        cloud.verify_markers(api,plan)
        before = cloud.target(api,plan)
        if before == 'EXACT':
            log.record('ALREADY_PRESENT')
            continue
        c.require(before == 'EMPTY', 'CONFLICT')
        c.require(api.used + 48 <= MAX_GETS, 'READ_LIMIT')
        c.require(not old_receipt(plan).exists(), 'PREVIOUS_ATTEMPT')
        c.require(str(api.session.user_id)==plan['uid'] and api.session.is_valid(), 'WRONG_ACCOUNT')
        body = cloud.make_body(plan,client)
        writer = cloud.SG(api.session,api.http)
        with db:
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,'reserved')",
                       (key,plan['content'],selection.fingerprint,approval,uuid4().hex))
        log.record('RESERVED')
        try:
            ack = writer.post_one(body)
        except Exception:
            ack = 'UNCERTAIN'
        log.record({'ACK':'POST_ACK','UNCONFIRMED':'POST_UNCONFIRMED'}.get(ack,'POST_OTHER'))
        # Never send a second time, including after timeout or an ambiguous response.
        if ack not in ('ACK','UNCONFIRMED','UNCERTAIN'):
            log.record('NOT_VERIFIED')
            return 3
        for delay in (2,6,12):
            time.sleep(delay)
            state = cloud.target(api,plan)
            if state != 'EMPTY':
                break
        if state != 'EXACT':
            log.record('NOT_VERIFIED')
            return 3
        with db:
            db.execute("UPDATE attempts SET state='verified' WHERE id=?", (key,))
        log.record('VERIFIED_RAW')
        print('Đã xác minh trên SG', i, '/', len(plans), flush=True)
        if ack == 'UNCERTAIN':
            return 3
    return 0


def main(paths, log, *, write):
    pwd = getpass.getpass('Mật khẩu hai ZIP gốc (không phải mật khẩu Xiaomi): ').encode()
    print('Đang kiểm tra toàn bộ hai ZIP ngoại tuyến...',flush=True)
    selection = prepare(paths,pwd)
    del pwd
    print('Ứng viên', selection.total, '• cần đối chiếu phiên ngủ', len(selection.plans),
          '• thiếu bằng chứng múi giờ',selection.missing)
    print('Bổ sung UTC+7 trong kế hoạch',selection.assigned,'• vẫn chỉ ghi phiên ngủ có múi giờ gốc.')
    print('Giữ lại phiên thử nghiệm, dữ liệu khác, phiên không rõ hoặc trùng lặp.')
    log.record('ZIP_READY', candidates=selection.total, missing_offsets=selection.missing,
               assigned_offsets=selection.assigned)
    with batch_ledger.exclusive('sg-sleep.sqlite') as db:
        previous = history(db,selection)
        print('Đăng nhập Xiaomi để đọc SG. Chưa có dữ liệu nào được gửi để nhập.')
        log.record('AUTH_START')
        session = cloud.authorize(selection.pilot['uid'])
        log.record('AUTH_OK')
        with cloud.requests.Session() as http:
            http.trust_env = False
            api = GetOnly(session,http,selection.pilot['uid'])
            plans = compare(selection,api,previous,log)
            if previous:
                with db:
                    db.execute("UPDATE attempts SET state='verified'")
            if not write or not plans:
                print('RESULT COMPARED WRITES=0')
                return 0
            result = transfer(plans,selection,api,db,log)
            print('RESULT IMPORT_OK' if result == 0 else 'RESULT STOP REVIEW')
            return result
