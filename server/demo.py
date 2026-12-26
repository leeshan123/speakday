"""Original bilingual practice examples for installations without a personal catalog."""

from pathlib import Path

DEMO = not (Path(__file__).resolve().parents[1] / "data/items.json").exists()

# Each pair is an action in Korean (verb stem) and English (base form).
# Keep the order fixed so saved progress refers to the same example after a restart.
_TOPICS = (
    (
        "취미와 운동",
        70,
        (
            ("공원에서 자전거를 타", "ride a bike in the park"),
            ("수채화를 그리", "paint a watercolor"),
            ("기타로 새 곡을 연습하", "practice a new song on the guitar"),
            ("강변을 따라 조깅하", "jog along the river"),
            ("보드게임을 하", "play a board game"),
            ("수영장에서 수영하", "swim at the pool"),
            ("야생화를 사진으로 찍", "take pictures of wildflowers"),
        ),
    ),
    (
        "공부와 업무",
        78,
        (
            ("발표 자료를 검토하", "review the presentation slides"),
            ("도서관에서 공부하", "study at the library"),
            ("과학 기사를 읽", "read a science article"),
            ("회의 내용을 정리하", "summarize the meeting"),
            ("새로운 아이디어를 메모하", "write down new ideas"),
            ("영어로 대화를 연습하", "practice having conversations in English"),
            ("일주일 계획을 세우", "plan the week ahead"),
            ("온라인 강의를 수강하", "take an online class"),
        ),
    ),
    (
        "동네와 나들이",
        85,
        (
            ("동네 시장을 둘러보", "look around the local market"),
            ("새로운 카페를 찾아보", "look for a new cafe"),
            ("미술관에서 전시를 관람하", "see an exhibition at the art museum"),
            ("호수 근처에서 산책하", "take a walk near the lake"),
            ("시내까지 버스를 타", "take the bus downtown"),
            ("동네 서점을 방문하", "visit the neighborhood bookstore"),
            ("지하철로 이동하", "travel by subway"),
            ("식물원에 가", "go to the botanical garden"),
            ("광장에서 거리 공연을 보", "watch a street performance in the square"),
        ),
    ),
    (
        "음식과 장보기",
        71,
        (
            ("집에서 빵을 굽", "bake bread at home"),
            ("제철 과일을 사", "buy fruit in season"),
            ("식료품 가격을 비교하", "compare grocery prices"),
            ("새로운 요리법을 시도하", "try a new recipe"),
            ("신선한 채소를 고르", "pick out fresh vegetables"),
            ("도시락을 준비하", "pack a lunch"),
            ("집에서 커피를 내리", "brew coffee at home"),
            ("가족 식단을 짜", "plan meals for my family"),
        ),
    ),
    (
        "생활과 이웃",
        91,
        (
            ("강아지를 산책시키", "walk the dog"),
            ("화분에 물을 주", "water the plants"),
            ("재활용품을 분리하", "sort the recycling"),
            ("마당을 청소하", "clean up the yard"),
            ("동네 행사에 참여하", "take part in a neighborhood event"),
            ("유기 동물 보호소에서 봉사하", "volunteer at an animal shelter"),
            ("옥상에서 허브를 키우", "grow herbs on the rooftop"),
            ("주변 이웃을 돕", "help the neighbors"),
            ("사진 앨범을 정리하", "organize photo albums"),
            ("중고 물품을 기부하", "donate secondhand items"),
        ),
    ),
)

# Each pattern has two follow-up prompts. The first supplies a new constraint,
# and the second leaves the choice of what to say to the learner.
_PATTERNS = (
    (
        "like to",
        "저는 주말에 {}는 걸 좋아해요.",
        "I like to {} on weekends.",
        "주말 대신 휴가 때 {}는 걸 좋아한다고 말해 보세요.",
        "친구가 {}는 걸 좋아하냐고 물었어요. 좋아하는 활동과 그 이유를 말해 보세요.",
    ),
    (
        "decided to",
        "저는 다음 주에 {}기로 했어요.",
        "I decided to {} next week.",
        "친구에게 내일 같이 {}기로 했다는 소식을 전해 보세요.",
        "{}기로 한 계획을 바꿨어요. 새로 결정한 일과 이유를 설명해 보세요.",
    ),
    (
        "usually",
        "시간이 나면 저는 보통 {}곤 해요.",
        "I usually {} when I have some free time.",
        "시간이 날 때 대신 날씨가 좋을 때 주로 {}곤 한다고 말해 보세요.",
        "친구는 여유가 있으면 {}곤 한대요. 본인은 보통 무엇을 하는지 말해 보세요.",
    ),
    (
        "didn't have time to",
        "어제는 시간이 없어서 {}지 못했어요.",
        "I didn't have time to {} yesterday.",
        "지난 주말에는 시간이 없어서 {}지 못했다고 설명해 보세요.",
        "{}고 싶었지만 시간이 부족했던 날을 떠올려 보세요. 왜 바빴는지 이야기해 보세요.",
    ),
    (
        "easier to",
        "저는 아침에 {}기가 더 쉬워요.",
        "I find it easier to {} in the morning.",
        "혼자일 때보다 둘이서 {}기가 더 쉽다고 말해 보세요.",
        "{}기가 더 수월해지는 조건을 정하고 그렇게 생각하는 이유를 말해 보세요.",
    ),
    (
        "used to",
        "예전에는 친구와 함께 {}곤 했어요.",
        "I used to {} with a friend.",
        "예전에는 주로 혼자 {}곤 했다고 말해 보세요.",
        "예전에 {}던 방식과 지금의 차이를 구체적인 예를 들어 설명해 보세요.",
    ),
    (
        "try to",
        "한 달에 한 번은 꼭 {}기 위해 노력해요.",
        "I try to {} at least once a month.",
        "이번 달부터는 일주일에 한 번 {}기 위해 노력한다고 말해 보세요.",
        "{}는 습관을 들이고 싶은 친구에게 본인이 실천하려고 노력하는 일을 소개해 보세요.",
    ),
    (
        "Would you like to",
        "저와 같이 {}는 건 어떠세요?",
        "Would you like to {} with me?",
        "토요일 오후에 같이 {}자고 정중하게 제안해 보세요.",
        "{}자고 초대할 상대를 정하고 시간과 장소를 넣어 권유해 보세요.",
    ),
    (
        "hard for me to",
        "저는 바쁜 날에 {}기가 어려워요.",
        "It's hard for me to {} on busy days.",
        "평일에는 {}기가 어렵다는 점을 이야기해 보세요.",
        "{}기 어려웠던 상황을 떠올려 보세요. 어떤 점이 힘들었는지 설명해 보세요.",
    ),
    (
        "a good idea to",
        "저는 {}는 게 좋은 생각이라고 봐요.",
        "I think it's a good idea to {}.",
        "처음에는 다른 사람과 함께 {}는 게 좋은 생각이라고 조언해 보세요.",
        "{}는 일을 고민하는 친구에게 다른 좋은 방법을 한 가지 추천하고 장점을 말해 보세요.",
    ),
)


def _examples():
    item_id = 0
    for title, count, actions in _TOPICS:
        for index in range(count):
            repeat, action = divmod(index, len(actions))
            stem, verb = actions[action]
            frame = (action * 3 + repeat) % len(_PATTERNS)
            phrase, ko, en, guided, independent = _PATTERNS[frame]
            item_id += 1
            item = {
                "id": item_id,
                "book": f"예제 · {title}",
                "page": index // 10 + 1,
                "row": index % 10 + 1,
                "ko": ko.format(stem),
                "en": en.format(verb),
                "phrase": phrase,
            }
            yield item, (guided.format(stem), independent.format(stem))


def example_items():
    return [item for item, _ in _examples()]


def example_prompts():
    return {str(item["id"]): pair for item, pair in _examples()}
