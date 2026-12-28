"""从京东海报的英文描述里提取主体商品并粗分品类。只用来让选图均衡，不当作正式分类。"""
import re
KINDS = {
 '手机数码': 'smartphones? phones? iphone phone-case phone-holder laptops? tablets? ipad earbuds earphones? headphones? headset speakers? soundbar keyboards? mouse mousepad monitors? cameras? webcam lens lenses drones? gimbal tripods? tripod smartwatch smartwatches power-bank charger chargers charging adapter adapters cables? cable usb router routers printer printers projector projectors ssd drive motherboard graphics-card computer gaming-setup microphone controller console television tv hard-drive memory pc e-reader stylus walkie-talkie screen-protector monitor-stand laptop-stand hub cartridge cartridges toner server desktop chip processor',
 '家用电器': 'refrigerator fridge freezer washing-machine dryer air-conditioner air-conditioning conditioner heater water-heater fan fans humidifier dehumidifier purifier vacuum robot-vacuum cooker rice-cooker air-fryer fryer oven microwave blender juicer kettle electric-kettle coffee-machine coffee-maker hair-dryer dishwasher range-hood hood stove cooktop toaster steamer iron shaver razor toothbrush electric-toothbrush appliance appliances water-dispenser dispenser massager trimmer clipper soymilk grinder ice-maker water-purifier',
 '服装': 'shirts? t-shirts? t-shirt tee polo jackets? coats? parka vest vests hoodie hoodies sweatshirt sweater sweaters cardigan pants trousers jeans shorts leggings skirt skirts dress dresses gown suit suits blazer blouse tank-top crop-top outfit outfits clothing garment garments tracksuit uniform sweatpants cheongsam hanfu jumpsuit overalls windbreaker attire down-jacket raincoat costume costumes',
 '内衣家居服': 'underwear bra bras briefs boxers panties pajamas pajama sleepwear nightgown robe bathrobe socks sock stockings tights lingerie thermal swimsuit swimwear bikini swim camisole shapewear pantyhose',
 '鞋靴': 'sneakers? shoes? shoe boots? sandals? slippers? slipper loafers heels flats clogs slides insoles? insole cleats footwear moccasins',
 '箱包': 'handbag handbags backpack backpacks bag bags suitcase suitcases luggage wallet wallets purse purses tote briefcase satchel crossbody shoulder-bag pouch schoolbag cosmetic-bag',
 '珠宝配饰': 'bracelets? necklaces? earrings? rings? pendant pendants jewelry bangle bangles brooch wristwatch wristwatches watch watches sunglasses glasses eyeglasses hat hats cap caps beanie scarf scarves gloves belt belts tie hairpin hair-clip hair-clips hair-accessories headband beads crown keychain keychains',
 '美妆护肤': 'skincare lipstick lipsticks lip-gloss foundation serum cream creams lotion cleanser facial-cleanser mask masks facial-mask perfume perfumes cosmetics cosmetic makeup eyeshadow mascara toner sunscreen essence shampoo conditioner-bottle shower-gel body-wash hair-dye nail-polish eyeliner powder makeup-brush makeup-brushes moisturizer eye-cream soap',
 '食品生鲜': 'food foods snack snacks bread cake cakes cookies biscuits chocolate chocolates candy candies nuts fruit fruits apples oranges cherries strawberries grapes mango durian meat beef steak pork chicken sausage sausages ham fish shrimp crab crabs seafood lobster noodles rice dumplings soup sauce seasoning spices honey eggs egg vegetables vegetable potatoes corn mushrooms cheese yogurt ice-cream pastry pastries mooncakes mooncake jerky hot-pot dried oil cooking-oil cereal oats oatmeal beans tofu dessert dish meal pizza bun buns nut dates seaweed',
 '饮料茶酒': 'tea teas coffee wine wines beer liquor whiskey baijiu beverage beverages drink drinks juice milk soda mineral-water alcohol brandy vodka champagne sake milk-tea cola tea-leaves spirits cognac',
 '家具': 'sofa couch chair chairs stool table tables desk desks bed beds mattress wardrobe cabinet cabinets bookshelf shelf shelves shelving nightstand dresser drawers recliner furniture headboard bench cupboard shoe-rack coffee-table armchair sideboard stools clothes-rack',
 '家纺家饰': 'bedding pillow pillows blanket blankets quilt quilts comforter duvet sheet sheets towel towels curtain curtains rug rugs carpet carpets mat mats cushion cushions tablecloth lamp lamps chandelier lights lighting light-fixture night-light ceiling-light floor-lamp table-lamp desk-lamp lightbulb bulb vase vases painting paintings wallpaper wall-art clock clocks mirror mirrors candle candles flowers bouquet artificial-flowers plant plants potted-plant sculpture statue figurine-decoration decoration decorations ornament ornaments incense photo-frame picture-frame lantern lanterns screen-divider sticker stickers decal couplets',
 '厨具餐具': 'pot pots pan pans wok skillet cookware knife knives cutting-board bowl bowls plate plates dinnerware tableware chopsticks spoon spoons fork cutlery mug mugs cup cups teapot tea-set thermos tumbler water-bottle water-bottles lunch-box teacup teacups glassware wine-glass wine-glasses kitchenware utensils spatula strainer jar jars casserole baking tray trays insulated ladle peeler',
 '日用清洁': 'tissue tissues toilet-paper paper-towels detergent laundry cleaner cleaning mop broom trash-can trash-bin garbage bags-roll hanger hangers storage-box storage-boxes storage-container storage-containers storage-bins organizer basket baskets umbrella umbrellas brush sponge spray wipes bucket hooks hook rack racks wet-wipes toothpaste sanitary pads mothballs pesticide insecticide mosquito storage bin',
 '卫浴五金建材': 'faucet faucets shower shower-head showerhead toilet toilets sink basin bathtub bathroom-cabinet door doors door-lock lock locks tile tiles flooring floor-tiles tool tools drill wrench wrenches screwdriver screwdrivers screws bolts pliers hammer saw ladder pipe pipes valve switch switches socket sockets outlet hinge hinges handle-hardware tape glue adhesive paint pump pumps motor welding-machine wire wires generator toolbox gate window windows bearing connector connectors sensor drain tubing nails sealant ladder meter gauge',
 '母婴玩具': 'toy toys stroller diaper diapers baby-bottle baby-bottles pacifier crib doll dolls lego building-blocks blocks puzzle figurine figurines action-figure robot robots model-car toy-car remote-control teddy-bear plush-toy plush-toys plush-doll stuffed-toy baby-carrier car-seat infant-formula formula playpen slide balloons balloon toy-set truck-toy high-chair toy-gun kite',
 '运动户外': 'bicycle bicycles bike tent tents fishing-rod fishing treadmill dumbbell dumbbells yoga-mat yoga basketball football soccer racket rackets badminton table-tennis skateboard scooter-board helmet helmets sleeping-bag camping hiking golf boxing gym exercise fitness kayak skis snowboard goggles jump-rope telescope binoculars flashlight headlamp trekking-poles knee-pads canopy hammock punching-bag swimming-goggles rod reel barbell',
 '汽车用品': 'car cars vehicle motorcycle motorcycles tire tires car-seat-covers seat-covers car-cover engine motor-oil lubricant car-mats dashboard steering-wheel headlight headlights windshield truck suv wheel wheels scooter scooters electric-scooter battery batteries car-charger dash-cam car-wash trunk bumper brake exhaust seat-cushion rearview-mirror tricycle',
 '图书文具': 'book books notebook notebooks pen pens pencil pencils pencil-case stationery calendar calendars markers crayons eraser stapler folder folders textbook textbooks magazine binder paper-roll envelope envelopes calligraphy ink whiteboard sketchbook planner cards card album albums watercolor paintbrush postcards scissors magazines',
 '宠物用品': 'cat-litter cat-food dog-food pet pets cat cats dog dogs aquarium fish-tank litter-box leash pet-bed cat-tree birdcage pet-food kitten puppy',
 '医药保健': 'supplement supplements vitamins vitamin capsules medicine medication tablets-bottle pills thermometer blood-pressure wheelchair ointment patches patch bandage probiotics ginseng herbal herbs contact-lenses crutches brace hearing-aid protein collagen test-kit nebulizer syringe',
}
ONE, TWO = {}, {}
for k, words in KINDS.items():
    for w in words.split():
        for v in ({w[:-1], w[:-2]} if w.endswith('s?') else {w}):
            if '-' in v: TWO.setdefault(tuple(v.split('-')), k); TWO.setdefault((v,), k)
            else: ONE.setdefault(v, k)
LEAD = re.compile(r"^(?:in (?:the|this) image,? )?(?:the|this) (?:image|picture|photo|poster)\s+(?:features|showcases|shows|displays|depicts|presents|captures|is of|is|portrays|contains|includes|highlights|illustrates)\s+", re.I)
BODY = re.compile(r"\b(?:person|people|woman|women|man|men|child|children|girls?|boys?|individuals?|model|couple|baby|toddler|hands?|wrist|foot|feet|legs?|family|lady|ear|neck|mannequin|figure)\b", re.I)
ACT = re.compile(r"\b(?:wearing|holding|using|dressed in|adorned with|applying|carrying|riding|pouring|operating|displaying|showcasing|with)\b", re.I)
CUT = re.compile(r"\s+(?:with|on|against|featuring|placed|that|which|in|designed|displayed|arranged|sitting|standing|mounted|being|set|next|surrounded|made|crafted|adorned|filled|containing|from|at|under|beside|inside|hanging|attached|resting|by|held|worn|while|suitable|positioned|for|are|is|has|have|was|and are|and is)\b|[,;:.]", re.I)
# 常只是背景、部位或形容词的词：只有做主体短语的中心词时才算
WEAK = set('table tables desk desks bed beds couch sofa chair chairs window windows door doors car vehicle cap caps bench sink food plate tray box powder shelf wheel wheels flowers plant plants mat screen cabinet cream dish pump glasses cat cats dog dogs light'.split())
def look(words, weak=True):
    """短语里最靠后的商品词就是中心词"""
    for i in range(len(words) - 1, -1, -1):
        if i and (words[i - 1], words[i]) in TWO: return TWO[(words[i - 1], words[i])], f'{words[i - 1]} {words[i]}'
        if not weak and words[i] in WEAK: continue
        if (words[i],) in TWO: return TWO[(words[i],)], words[i]
        if words[i] in ONE: return ONE[words[i]], words[i]
def kind(text):
    first = LEAD.sub('', text.strip()).lower(); words = lambda s: re.findall(r"[a-z]+(?:-[a-z]+)*", s)
    head = re.sub(r"\b\w+['’]s\b", ' ', re.split(r'\.(?:\s|$)', first)[0]); piece = CUT.split(head, 1)[0]
    if BODY.search(piece):
        act = ACT.search(head)
        if act:
            for part in re.split(r',| and ', head[act.end():])[:3]:
                hit = look(words(CUT.split(part.strip(), 1)[0]))
                if hit: return hit
    # “a set of bowls / a bottle of perfume”：of 后面才是商品
    if ' of ' in piece:
        a, b = piece.split(' of ', 1); hit = look(words(b)) or look(words(a))
    else: hit = look(words(piece))
    if hit: return hit
    for w in range(len(seq := words(' '.join(first.split('.')[:2])))):
        hit = look(seq[max(0, w - 1):w + 1], False)
        if hit: return hit
    return '其他', ''
