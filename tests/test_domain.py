from secret_blue.domain import JoinResult, LeaveResult, Lobby, Player, StartResult


def test_lobby_accepts_between_five_and_ten_unique_players():
    lobby = Lobby(chat_id=-1, initiator_id=1)

    assert lobby.join(Player(2, "Ada")) is JoinResult.JOINED
    assert lobby.join(Player(2, "Ada")) is JoinResult.ALREADY_JOINED

    for user_id in range(3, 12):
        assert lobby.join(Player(user_id, str(user_id))) is JoinResult.JOINED

    assert lobby.join(Player(12, "Grace")) is JoinResult.FULL
    assert lobby.can_start


def test_only_initiator_or_admin_can_start_a_lobby():
    lobby = Lobby(chat_id=-1, initiator_id=1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))

    assert lobby.start(actor_id=2, is_admin=False) is StartResult.UNAUTHORIZED
    assert lobby.start(actor_id=2, is_admin=True) is StartResult.STARTED
    assert lobby.started


def test_lobby_allows_members_but_not_creator_to_leave():
    lobby = Lobby(chat_id=-1, initiator_id=1)
    lobby.join(Player(1, "Owner"))
    lobby.join(Player(2, "Ada"))

    assert lobby.leave(1) is LeaveResult.CREATOR
    assert lobby.leave(2) is LeaveResult.LEFT
    assert lobby.leave(2) is LeaveResult.NOT_JOINED
