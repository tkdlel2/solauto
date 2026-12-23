import os
import sys
import time
import base64
import json
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window
from register_all import open_tab, scroll_list, go_to_top, same_picture, WHEEL_NOTCH
from enhance_once import open_collection
from nav_test import click_at

# fav_cleanup.py - cleans up the star list of the Collection "Favorites" tab.
#   For every starred collection it opens the item source list ("Monster kill") of each item, reads the map number
#   of the lowest rows and decides:  number <= MAX_OK_MAP -> keep the star,  number > MAX_OK_MAP -> take the star away.
#   Numbers the program cannot read safely are NEVER removed ("unknown" = keep).
# DRY_RUN = True : only looks and writes fav_report.txt (nothing is changed in the game).
# Emergency stop: Delete key in the SolAuto window, or move the mouse to the top-left corner of the screen.

DRY_RUN = True
import os as _os2
REMOVE_PLUS7 = _os2.environ.get('SOL_UNSTAR_HIGH', '0') == '1'      # a collection that has an item at +7 is too expensive to enhance -> remove its star
MAX_OK_MAP = 39          # hunting grounds 1..39 are fine
ENTRY_RULE = "any_far"   # "any_far": remove the star if any item of the collection is only found on maps above MAX_OK_MAP
                         # "all_far": remove the star only if every item is
MAX_ENTRIES = 80         # safety limit per run

NORM_W, NORM_H = 1267, 722   # every picture is resized to this size before measuring (same as a 1280x720 game window)

# ---------- layout (measured on a 1267x722 picture of the game window) ----------
STAR_X = 64
LIST_TOP, LIST_BOTTOM = 135, 640
TILE_XS = [868, 806, 743, 680, 617]      # item slots of a row, right to left
LINK_BOX = (920, 495, 1060, 535)         # where the "Monster kill" link of the right panel is (x0, y0, x1, y1)
LINK_CLICK = (1000, 511)
POPUP_CLOSE = (983, 169)
POPUP_ROW_YS = [287, 353, 419, 485, 551]
POPUP_NUM_X = (700, 915)

_LINK_B64 = "iVBORw0KGgoAAAANSUhEUgAAAGQAAAAcCAIAAAAY8Y2vAAAWj0lEQVRoBbXBebRcVZko8O/b+4xVp+pU1a0735uEJCQkIlMTGeQBoigo8AI8ZQyCBgjwWmRGoJsGG7SnxWqeiCAgg8qLaZmHthkEEwhPIRKBJGS4SW7ufG9Np+rMe+/vYa1VvXSt/Km/H7rFAnQQM6SIOAgdCQBSSUw3NcvOS5kkkRKJQiWBx8ikbnPdgrAF+yOJ4K+JEPZPEewPIfxFoFsswH/jZhI2QSZOxtRNO1TYEpQqLZd6BgMNpFJCMqa4maAVSXQwgf2RRPDXRAj7pwj2hxD+ItAtFqBDN7Mi8lHFiBgKFUoEu8DdbhlL1FFPm8Kb1VXiZLPIND8WOsJ+SSL4ayKE/VME+0MIfxHoFgvQIQVxpnRGqZQRMXdg0YrPnXLkcZ/bQd1pY3rf5rc+fuvlxuj2vA4ZQ4/jNAUN9kcSwV8TIeyfItgfQviLQLdYgA7pBdmM7uvm4OdX9Zy8urD44LQyudiJR3c188v7pyfHeiNLSXj69UfDjWs/PbfnA2Q9TlEESSCEMgxCMAkMQU2mazoLfd+xzIylNb161jQBVEW4WdOIW3VUcT5nRKGnEOwsVvTPlOZ+a6Y0k3Wlnu+BGQviujQl5rqDuT19fQsrsyMku+2DSG0LIeeb5rzGXMHifwgWdxsfB/l83JJCFEGvQK5s+TPScDPRTINMyH9qoLWp2gXRmAnmcFews+Iesby5YzRhrf4DDH8qH04ZhdwEHOo2NySaY2l6zWdLzMp2tSyjj3fr6VRis7BKxQEVzKFbLEBHwc6nZvbwr3xt+ZdXzVgDe6brhy7p3/HeOz25gVomydqZHpkbn5wWmSbu2vBff3eNNlDCWMReqBk6OlacJDxVGeCWmzaavuNkW34Yxsp0rDhKua4RxEkApZypUs2ySl6LUjAU03NO0hzfncsZpfkHjY+Px/VKNmuEaBtWvuDtmyr2H0C0OwkcWKBoWyAdALTCSt7Kzsz7irbzF8LWbakACvmoYhZ74tmZEGAozyYSrd5/3JKJ13elpqOV7XI5aW2udh88NPZhzoK9GkBazPi1poR44RcyI68aOa3kONMB442q95lzcMvLessjt5iD0NPyWR6hWyxARzNIVffSb/zzYzWrjDof6u8e37tH1/WslHtb1VjILr3MzUxpINvY9va6797CmjsMITVByJk0ODFkiTQUNL0QGC/3DlSaYZLI4sC8RiskZAMm+M2axmQr8MBkEUqwDACVmW4ceOKXatIaffc1h1rFnn5P2WFKKRlGZVe8YPlQqzYWTHWlXZY+lRpatfswc3pXJt937K3rPvzRBbt27cpGrZJb8KTTCGC4nNs37mXyOg4sO/mmB165/riBNBZBNA1RoMXnPPuHV2+8XOzZGqhWir29lu9Jvuqhdzb8wxmjk7OtmTmt0D2UjU+8+41f33PV5OaNdu88O61PNSLLBHSLBeiIrK6zv3NveuAJys7W922dXzTmGkHEnDz4dlcXNxy/JZqtwLQwq8Lm6Mjzt5zBmN7j5IKg1RShnXU0yXgimyuvP+/8CwGAkMdxHMax3mY056A5u/bfv5fu/rDAwu6sCSptNoN8rz149u3Twt317D326Ha9aLV4ScYxJc0eN3fSD1/u9dRsuZxhizycrZvdr10wKKsTqdVz9UvTT/3tUfv27irEFdMwAkqaAbg5lIX5fnU6v+y407/75E8vWAiFQdi9FzJ6YVH+5IdH1512mhVXKBmLE99ijYj0b6z9eMM/nLpjx4jLZIo2cPa3z878eM3nah+9bZeHHFWb9ilrSXSLBehoFJdcfPt9o7ynb3hw3wfruwyVLQ9PhppNdQ6mU+yu+X6jOndgf18um9k1PvbBD9ZM7tzhMk4qaqUBM0yKyDEy5QOPuvSSi+/8+1ujVn24rzw7MVou5PyWF5x03sVnn/6D71xjJQ1Rr2maIdDklhPLyoX3vbnHow3/fHlv431AbbohBopW5PQLz7volxuevu7b43Nb3AYA7qPCgBNWLYpG4sylT00+ftEhGmM5VZuu1qnQB7k+qM7cufZXMmpt8bTw00f2fvjqVCGzqBned8vNcvaDi/9j7pUbV1U2P1Mqwld+GXVhY8t0s/E3i7p/v9027OGcfve1N8DOp9c8Pfnjy443Z7YletZRjdAqGdJHt1iAjlNufmjZimPe27a92fIOWjw/VbR3Jsx0Lyj1GGIuavmRysrhgk1jEztHJ42FC90Pn1n3yMOqOlt0bcFUmIqoEfR09ePhK9ZcuvqOK9eAX9PKBVGbNmxTYypz8FVrLjjz+zeu7jUjkdQDlE1BkC+4vYeed90/+QKfuvdW/4NXukwClRhAtdSMY3ntxon7V50bzLyfCXSF45FZduMmiLjBzctfrLx81WerczWKZiI7485UBxctnNw1Mge2CcmCz648/NLvb7jj1DFVL7d08sngUxeu3f2TK0/R2OiUF4KfhdSHUt85j295566Ve9/9nW0q3c4py73o0Y9+euVJucbOuVDqYUUW+2Wrgm6xAB3zV/3raSccdvcNl2mWfvqqK6mwINu9AJk5Gs7M17o4sqoYj0b/sOGhnwShWn3f/cG7L6x94AH0KgVHT1GQxr1qUM51zR1x5dXXXJOmqZTStPRsNrtt27YFCxZMW1U5MbL2igugOdmFqpjNK7K1TOG0ex5d98j9S5YunnfQoU8+9uPoozeH+t2x0bFS73AY0qmPvfab22+aG3tzaQoGq+1uQsv6FFge5Epn3/PGpptPHt2+S4qaNTxYStjEtD/UV6hCPoNJ0rVw5T+ufeKiA/tbE0zPzJpDcTjyv1+beWjV8Uk4p3K8PDfTl8OtdbrgiR1v/P1XgCge+9hrySjffeHDm//jui/rUx+mPKfHNVEaUlEd3WIBOjJnfu+onnTLfz48NTPpsf6zbn8gYTkdkYbK2pjf313aNbNp/dp7m6+vH1hy6AnXXrf5uZ9uefP1sqWlYd2PW6X+Pr8Ro0DNEk3ft3IlPxIHHXHU//zahf90510QC03NZiDNa0ojnItZKzN4wMnnHb9y1fp1j0yt/1ngVY686NbDTvjSpqd/tOmFJ7S+edrubbmhRcev3VoYm6tBbRj7poKdL3zYOM7VjjmsZ9yrVPqO37j6EGj5cTRV1TgXLb00pGpTiVGC2vRxF1259LzbXrzm6Kmmc87198OSYw2+fSTp8e74+sQ7v4mzbmpE5Ffc5ccce9frM2tv2vjsM0BNxk07w7/x+NZ115za+PAto1jmUaVp96BsoVssQIdeGDjxkqvrHl9/38NFaFR6jC9cfbvVe0QQdS1eaG9Z/9i7j/+A75syC/OHz7xo4VnnvHfdiRN7RhK/1dtdYIY5VQuF0vRSX67VEM26x1OXBvrPOPuwU05+81s3TubnCnEry5lXbzg9C5PSwstv/f60Fz780EOFPa+1wgjMjAAcXLL8/EsuJcv+Pz+4L973hqvcYx558c07bw63vQEDueUTM1u0TA5talRalnPFc1MvXn/C6JaPe4pGzYs1irmmG5lcLSUyimdddVNueOlv3vswfvy7qCpVk4cafe3nY6/duLLyu7e7ygdWktEBI3v0WWsaR50pkuC9O75pTm0LeyxN2Bc/N/rkucfU4o/7ZPdYOmFSSbcVusUCdDhGz2duupUtX4GebyZzesF67vmNpxz51bisj07smhkb+dLRf4MNr1KpFOYP7arMbbxhlcHIsTUQ6cRMHVBb+pnPnvSl02sHn+n22CZRMpvscvLdAyV8d4dzkLu3Zdn+VE8688Ct34LWbFfJqO8b6ctD0jBbUZzJF1JArxk4/f22W5wd2Z3FsJBYF7y0+clrLqtvXd/M8KVea1f3sPAb87v4Xp+vvO+dX992CikMJ3d29QxylQZJWqs0odg7tOywi6667u5bbr/2X/7tkbtvq3+wASzDZGr1L/Y9d+MX4oltMy1lgC2WHrzmO3f98Nu33XL3d59Z/9yWXzw0z4RZCV99cuuvrvzyXPMDs8q1PiA/F8gqusUCdDQigE+tOOW2e3uMYtKYgi59rurnpZtEW51s/2QNWL6X5/TF/bmRt196/clHjB3vijDUmbJNkxCbkRTcNrJu1KjAQQX2+925LDQyhiVsnsQhRDmnL6rN9OSdRGrTnoCuQc3OiInRLkd4LV+3rUwu3wqDKEl1O6MZuhUEUAkuf2HzE7ddG01sryAONia8xSu6M2rk3TfNgQMuW7dj7TcP9eqNaHJMz9g526jWfHtgQXl48Vnnrnrqmaf3bVy/4rRTP3vpDS/ee/eOV1/rsvjqn257ZM2hIhipoVEuHHbs9Xdu3vR7/9VfhE1v9UNrn3n6qblnHjXczBfv3/j61We00u3JXi8/z4qqRixr6BYL0GHqpaOuuL6RW7J04JCZ6fH8gkIQNtWUx6y51rQ69LAvflT19yS14V5zdv2vVmTNn//oBpkmqBLOGedarDBIFCVqyYqV804/4qM7/o1n1Zhqzmtw0ZWPg6QitUXz+8Y+3mQCuMXuasMzNNlXcsZSStM0iiLgLOvYABBGkZISykcAx3MfXd/a+f5gOV/lTmZq6z5jcPCjZ/7v/d8Tma6vP7752SuOrE1M9Bdt0LPTUxODi5eNVeM7/+XeF1566aP33hL1qdSvmMdceOXKz720bu2Wt9+8dN3el27+/MT2TX3LDjrzpnvG/zD6ws8f5LAviYKhwaNXX3PLY88/Uf3dW6c/umnd+cfqzizsC6OMR0E26yK6xQJ0DNfMI2+5ZaRvUfeBK2rNlpJ+dmxyx5PPH37zmucf++WZJ5+pd5f3JI2eXpf2jSY79rz648u4hqhIikQR6qZt2hmmGXr3MSfd/PUnv3aZ6Ygm1ZcIZ4JBmJAsp+D7paEF1di85Pb70u4l416UdQt5r5HL5YRIoigydE4khRC6ob184fyoBXLePAqnkCjWe3v0ymxaiNNsjx3NBOqSx9//7T+esXvXHlWfihIGnDDjOj3zScu0vDpMj1qGsCim0uEqHG+2asZw///6ycdPX3F8vj49W5X86BPZb19Bf4YGyk4uE348ygu9TWcIvb3f+vXsfV9cpvSxYmBX0lmbd2VdRLdYgA4RiXDJktOv/g6yvibpMm8szGcrb71THzygZDtMCM3WfRHkcllo+k/eeVd+7i2ZpEIITdNM02SMeX4rCeNPfeH0z3/7snsvvQ78Koi5ku2ECYZukXuz4IcFDnEELK8JZmUde3ZmFowSMAagmGHoup6EAQC4rtvcO10syjmvr3fYrtSbwnc0e1J4Fujp8IC1b6pyxfOja795SMMLTBGgVTJM5vmRmSsG9SYglt1s7M105zIT462DD+zdK+LZmelL3lI/u/Ao2rld412hrhUz+7IsHR+DYqGoYNZXAPanzXjsW29Uf3busXun/l8PlSs442gDQVJDt1iAjkZSN5Yt7coO9uFgE52jLl/1/PqXzj7hf/zktjvPWn3ZR9PThxx6xO9eeW3PO292FfRqddyZm+KcE0PxiTgBgGzGymYz+4ZOPevv7gzJObxcmErmksZcj6eNlLIL08ygra676CzwqxojDilGtZwhM1nheV6SKNPUOedxHCcJAYBpDln5ejidN0qJnyiWdJV6a3ro7FVpLpqAXNf5D/72v77z+Ynpeo5TLWIESRqEIFX/wKBXr3POSWHT88q9A0llLNXBKeXOeHDrK7edObt1U8oLedlsZVQSiPndC5vNZjWYNfKmGxlGFpff+tTeH948Mv1uWXQ1bA/TchBX0C0WoGMR6h9UZyljFOxh3n3ASau/+Z/PP6fvGS9P/J6WH7I15d+4+pbn/v1+NvK+i5NCJRU7J6UkhrpmciQpEpISGQ3EcZztGSGz6GGUaYXoHUe9G3gAhEBh0VAcwE9UAmAwqaFK4gznXDPMNE2TWBi2ret6GMTKNiVO5sOuJlb0TAZaee5MmR6kTp8VTNVSUAtWurMvN0JRsCxPGLbFReQ7Jo+aLSfr+ImKlZbJdzV4ajUncornSI3YJ5nerwuOaNn5TMMTWk+o5aN4DEyDpaUMRBRMZTSYPfiC3EcvRVqtJN263RKBa+U4usUCdJAMDNMOU2lmCrVWdO1Ntz706BONuUoBvUBArqv/q+d//cEHHzSZDGfHe3u7KmHL4IyTIiEZIjJDKJakimHC2hCRiACAMYaIaZoyxhCR2gAAEdkntFgpJduICBFZmxZpAIAdAICIABCg1HUdEaWURMQYAwClFOMptBERABARtFnCgjYigjYiAgBEDn8OEQEgRsU5klRCCIak6zpjiEToFgvQoTOVSklcU8QTBSec9MXfvL0xDiMXgkAop9i7/LAj3377bROljDzH0CIEDUEDkkKkaSqIa7qtWRmW1KFNKQUAiKjrOuc8SRIigj9HRCrNISIAICL8iaapoI2I4L8RIfsjIlJpCkqBpnFNA4BMQIgIANgBAIhYhRA+gQifwD8CAERUEvaDCBAZACIhKFRSSaFkSkToFgvQYejoB5FlWX4Y66aRyTheK0BEi+JYkJbJE9PjOGYkHIPFQRO4AaB0jSFinCQpsVyxXOzuTUvLlFKyjYg456Zp6rqeJImUUikFAIwxRJRtSRpwznVd55wzxohItQE1qUMpRR0O6ogopYzjWClltDHGApbBNtaGiIwxRARqEpFSSnYopYjItrLQRm0AQEQAYDAukxRB6Uhp2GrUa4HfQEXoFgvQgUhKKcaYEELXWKvVyuVyjCFKlRIJ0lutIO+6QNLUlIxjhYYUCedoGEYiRSDJKZa7+wcbzjKllGwjIs65YRi6rhNRmqZCCETknCOiECJNU6FqnHNd1znnjDEiUm1G7AEAESmliEgpRUQAYDMNEaWUSZIopQzD0HUdEZumgx2sDREBIAexUkpKKTqklESUy+WJCADoTwCAoZlx6CORbbAkaFVmJiO/yRDRLRagI05TJ5eJ/MA0tCSJSSonYwkhFDDOtVYYaZrxCSIZB75tW4xbUegTScMwEimacQqG7RRKWnMO2qgNADjnjDFd19M0FUIgIuccEYUQaZoycrGNMQZtRAQAgaGgjdqgjT4BoGkaEQkhSCmuaYwxAMjE+AloQ0RoQ0SPJbA/nOlEBAD0J+ATlqnCABhksxZT0m/VKU0sy0K3WICORCa5XK7V8LLZbKvZyGazaZqIJOWaqWlaKwhLpVIURYjo1Wuu6yLX4jgkJXRdJ4AwVQI46qYdzjGGjDEAoDYAQERd16WUSikAYIwhovwjpWsWdQAAIgIAIgpgAICI8OdikrquM8aklEopxhgAKKVsIgAgIgAgImgjIsU02B+GGhEBABEBABEBABFJi8kkRUTL1BFRiZQxZhgGusUCdDAGSikppW6ZcZRaluX7vqZpRPgJIZK840RRhJwnieCcC5SMFCelcc4YU6gr4gJYSMjaqAMAEBHaiAgAEJGIoA01D9qICAAQEdqykYL9SZTUdZ0xJqVUSjHGEFEpFVsc2ogIAIgI2opKo/3RuAEdRAQdyBQRSKWIUBISAiInhugWC9BhmnqtVrOdLBDTDDNVMgqTnJsP/VClqaFzIQQiGoah6abn+4qlBmcakEoFECEzFGhCgskjbCMipRQAICJjLEkSxhgiAoBSCgAQkTEmUwP/BABQW2pKACAiACAiaCMirkDTNEQUQiilOOeISERcaLA/Poa4PyJV0IGI0GHImDNdAcZSKeDcsAm5UPL/AxHa++KCH9stAAAAAElFTkSuQmCC"
_DIGITS = {"5": [[100, 162, 161, 160, 160, 96], [117, 86, 28, 29, 27, 28], [136, 67, 27, 28, 27, 28], [154, 126, 154, 152, 103, 30], [136, 80, 33, 48, 142, 100], [28, 28, 27, 29, 61, 149], [78, 28, 27, 27, 59, 149], [150, 93, 32, 44, 138, 100], [52, 130, 159, 152, 99, 30]], "1": [[54, 134, 158], [149, 94, 158], [35, 47, 158], [27, 46, 158], [28, 48, 158], [27, 46, 158], [27, 46, 158], [28, 47, 159], [27, 46, 158]], "2": [[36, 115, 157, 156, 114, 37], [122, 117, 39, 37, 116, 120], [113, 45, 27, 27, 55, 151], [28, 28, 28, 27, 93, 121], [27, 27, 27, 66, 152, 44], [28, 27, 64, 153, 59, 27], [27, 67, 152, 60, 28, 27], [66, 152, 56, 27, 28, 27], [160, 163, 160, 160, 160, 154]], "3": [[28, 94, 151, 159, 126, 42], [94, 136, 45, 33, 108, 128], [66, 49, 27, 28, 55, 153], [27, 27, 27, 37, 115, 111], [27, 27, 111, 164, 139, 38], [27, 27, 27, 38, 115, 118], [60, 37, 27, 28, 56, 152], [127, 116, 35, 37, 113, 122], [41, 120, 157, 156, 116, 37]], "4": [[28, 27, 27, 31, 140, 158, 27], [27, 27, 27, 110, 134, 158, 27], [28, 27, 75, 144, 53, 158, 27], [27, 48, 154, 54, 46, 159, 27], [31, 138, 88, 27, 46, 158, 27], [107, 123, 27, 27, 47, 158, 27], [164, 164, 164, 164, 164, 164, 164], [27, 29, 29, 28, 47, 158, 27], [27, 27, 27, 27, 46, 158, 27]]}


def log(text, fh=None):
    print(text)
    if fh:
        fh.write(text + "\n")
        fh.flush()


# ---------- pictures ----------

def norm(img):
    return cv2.resize(img, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA)


def shot(win):
    return norm(capture_window(win))


def click_n(win, X, Y, pause=0.7):
    click_at(win, int(X * win.width / NORM_W), int(Y * win.height / NORM_H))
    time.sleep(pause)


def _link_template():
    data = np.frombuffer(base64.b64decode(_LINK_B64), np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


_LINK_TPL = None


def has_monster_link(img):
    global _LINK_TPL
    if _LINK_TPL is None:
        _LINK_TPL = _link_template()
    x0, y0, x1, y1 = LINK_BOX
    # the link may sit a little higher/lower when the item has a longer name, so search a wider band
    region = img[y0 - 40: y1 + 40, x0 - 30: x1 + 30]
    res = cv2.matchTemplate(region, _LINK_TPL, cv2.TM_CCOEFF_NORMED)
    return float(res.max()) >= 0.75


# ---------- reading the map number ----------

def tan_mask(img):
    reg = img.astype(int)
    b, g, r = reg[..., 0], reg[..., 1], reg[..., 2]
    return ((r - b > 22) & (r > 105)).astype(np.uint8)


def segment(img, x0, y0, x1, y1):
    """Letters of the tan coloured text, left to right: (left, right, top, bottom)."""
    m = tan_mask(img[y0:y1, x0:x1])
    cols = list((m.sum(0) > 0)) + [False]
    out, s = [], None
    for i, c in enumerate(cols):
        if c and s is None:
            s = i
        if not c and s is not None:
            ys = np.where(m[:, s:i].sum(1) > 0)[0]
            out.append((s + x0, i - 1 + x0, int(ys.min()) + y0, int(ys.max()) + y0))
            s = None
    return out


def _is_digit_shape(g):
    w = g[1] - g[0] + 1
    h = g[3] - g[2] + 1
    return 2 <= w <= 7 and 8 <= h <= 10


def _is_period(g):
    w = g[1] - g[0] + 1
    h = g[3] - g[2] + 1
    return w <= 2 and h <= 3


_TEMPLATES = {k: np.array(v, np.float32) for k, v in _DIGITS.items()}
_LEVELS = {"5": [[13, 43, 77, 85, 85, 86], [12, 65, 89, 61, 49, 52], [12, 69, 72, 23, 8, 10], [9, 75, 86, 71, 70, 36], [12, 79, 105, 64, 71, 97], [8, 10, 10, 10, 14, 83], [23, 64, 50, 19, 10, 79], [14, 81, 79, 25, 28, 90], [11, 34, 91, 117, 117, 75]], "7": [[25, 64, 84, 84, 84, 84], [19, 39, 48, 47, 48, 91], [15, 13, 13, 11, 34, 81], [14, 17, 15, 12, 70, 68], [16, 17, 14, 37, 85, 47], [13, 15, 11, 66, 77, 30], [15, 14, 24, 88, 61, 17], [14, 11, 51, 89, 43, 12], [13, 14, 78, 86, 32, 13]], "6": [[16, 16, 12, 41, 68, 32], [17, 15, 18, 85, 68, 22], [16, 12, 61, 84, 34, 14], [13, 30, 93, 74, 38, 17], [12, 64, 107, 91, 101, 89], [13, 87, 63, 18, 19, 91], [23, 92, 51, 14, 11, 84], [13, 82, 72, 22, 30, 95], [11, 30, 87, 112, 113, 68]]}
_LEVEL_TPL = {k: np.array(v, np.uint8) for k, v in _LEVELS.items()}


def classify_digit(img, g):
    crop = img[g[2]: g[3] + 1, g[0]: g[1] + 1, 2].astype(np.float32)
    w = crop.shape[1]
    best, best_score, second = None, -1.0, -1.0
    for label, tpl in _TEMPLATES.items():
        if abs(tpl.shape[1] - w) > 1:
            continue
        a = cv2.resize(crop, (tpl.shape[1], tpl.shape[0]), interpolation=cv2.INTER_AREA)
        if a.std() < 1e-3 or tpl.std() < 1e-3:
            continue
        score = float(np.corrcoef(a.ravel(), tpl.ravel())[0, 1])
        if score > best_score:
            best, best_score, second = label, score, best_score
        elif score > second:
            second = score
    return best, best_score, second


_TOWER_B64 = "iVBORw0KGgoAAAANSUhEUgAAACcAAAATCAAAAAA2I0tSAAAB20lEQVQoFV3BXUtTAQDG8f9zXHOE5FuUCmehN/ZGli3QXeRNlrvbTel3rE9QEeRiKGR4FEINBY97UUqzQE2H52mbSNDvpxBkJBuZNmGQEQaEhRUCMghzIbCFuSDTImUxLUIGI0sG0yIjLMsK+Y8wAgzCMsJIWYMwTZItkdAkTEtgIyOFSLYckIAk2wQkgATYHU4AhVJfum7yqZIUjvX+WK4xU41A9/oT2Nx7WY6RlUWPuj5CPlVi5M721ujASqVQi0DF7S38p/FqIcZWls4nmQ8Jk1fmnffSWefUXlSoRcjFoVOSt9W5nsqnX1bIzYlgYdf5VIkJLTXSU7urM9UIKK6tG5gr78hSmBm7dpRZPJlMzXv47s7W6I3VSqEeYYprG3R2HxbLMUIPculykksv3k6VIDvW//1L3YVaBLy4de7Tg8Xn5Zgg0f3u/WOn02e51DyXCrUVjAZPfp+LiW/7BoUMXd005DtKCMh0dR1O1pZpmq5vNOTZchwkKGT8+vtE6uFgMDeAG8eHXx9WIoSnh88T1Psmxijkcd87gUGmLZipRpJ5Vl9vBJ4tx3KgkPGnRxh+fo4tC0OhHhl5eiQx9LzehkAhbcLIMk0ybTIyMk3Kmn8Cm0sybVIC+gu5V+9Gp9JJQQAAAABJRU5ErkJggg=="
_TOWER_TPL = None
TOWER_MIN = 0.80          # "Tower of God" rows (no map number) match at 0.92+, every map row stays below 0.65


def tower_score(img, row_y):
    """How well the words "Tower of God" (the text of that area) are found in one row of the source list."""
    global _TOWER_TPL
    if _TOWER_TPL is None:
        _TOWER_TPL = cv2.imdecode(np.frombuffer(base64.b64decode(_TOWER_B64), np.uint8), cv2.IMREAD_GRAYSCALE)
    gray = cv2.cvtColor(img[row_y - 16: row_y + 16, POPUP_NUM_X[0]: POPUP_NUM_X[1]], cv2.COLOR_BGR2GRAY)
    return float(cv2.matchTemplate(gray, _TOWER_TPL, cv2.TM_CCOEFF_NORMED).max())


_SKY_B64 = "iVBORw0KGgoAAAANSUhEUgAAACQAAAASCAAAAAAWSCP0AAABtElEQVQoFSXBP29NARzH4c/3d9oKOhjagfRcfQmSrqQWkaaiBolBYrGIrZre074B7rnVhMTMoKPV0EmE+FMRGjYxiUQTirgYrvP7upfnUQlSIv4JGkKkZSjSDIVKpEQySoGBMNEILMtEolJgECaSgSItoUbggiZSUkvYF+/vKKsu1tJ1YSkjY/TIVqRXO9GoxckpHej1ub1cC5bWhaMRjv1n7gpVnWg0TYNcNFCtOZrlbwb09mnhqdO3ZmZy8hqohPG5Q78fvKPqCqXDLozlhdH328lKx6hFnP34ZPLcxtf2bu/ZcWFkYGN23+aFl9u5ehU0ncXiejK386pdq9ibYkic6m32x09s/lztKFVKV272Nf9hu6qJsfOAzNabkT+RDMw+lFXKC78eH5y/01vpRPLf0f5zqL4YNNE1OpzsOdb68eiT2l1r5FKPgbEXr1PtWpj2mqUSIomEqoaxyzeKRpiBlVoJy2uESoEJ46prjS5+Zuj7Pah2jTxRg6bThE0kYUOkjCxDpAATKmWEGVA4kQWYsKFIpZBKIFIWloVBhsiw1CCDpJKChshIIgEZIqFoKNIM6S8XDNgt78ORGgAAAABJRU5ErkJggg=="
_SKY_TPL = None
SKY_MIN = 0.78            # the words "Sky Island" (하늘섬) of a source row; this area is not used either


def sky_score(img, row_y):
    """Best match of the words "Sky Island" in one row; several sizes are tried because the game window may be scaled."""
    global _SKY_TPL
    if _SKY_TPL is None:
        base = cv2.imdecode(np.frombuffer(base64.b64decode(_SKY_B64), np.uint8), cv2.IMREAD_GRAYSCALE)
        _SKY_TPL = [cv2.resize(base, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC) for f in (0.97, 1.0, 1.033, 1.07)]
    gray = cv2.cvtColor(img[row_y - 16: row_y + 16, POPUP_NUM_X[0]: POPUP_NUM_X[1]], cv2.COLOR_BGR2GRAY)
    best = 0.0
    for t in _SKY_TPL:
        if gray.shape[0] < t.shape[0] or gray.shape[1] < t.shape[1]:
            continue
        best = max(best, float(cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED).max()))
    return best


def read_map_class(img, row_y):
    """Reads the number at the start of the map text in one row of the source list.
    Returns (class, text) with class 'ok' / 'far' / 'unknown' / 'empty'."""
    x0, x1 = POPUP_NUM_X
    if tower_score(img, row_y) >= TOWER_MIN:
        return "far", "tower"          # the user does not use this area -> counts like a far map
    if sky_score(img, row_y) >= SKY_MIN:
        return "far", "sky island"     # same for the Sky Island areas
    gl = segment(img, x0, row_y - 20, x1, row_y + 20)
    if not gl:
        return "empty", ""
    digits, period = [], None
    for g in gl:
        if _is_digit_shape(g) and not (digits and g[0] - digits[-1][1] > 4):
            digits.append(g)
            continue
        # the number must be followed by a real period sitting on the same baseline
        if digits and _is_period(g) and abs(g[3] - digits[-1][3]) <= 1 \
                and 0 <= g[0] - digits[-1][1] <= 5:
            period = g
        break
    if period is None or not digits or len(digits) > 2:
        return "unknown", "?"
    if len(digits) == 1:
        return "ok", "1 digit"
    label, score, second = classify_digit(img, digits[0])
    # clearly the best template (the others score far lower) -> accept a little lower scores as well
    if label is None or score < 0.80 or (score < 0.88 and score - second < 0.25):
        return "unknown", "first digit unclear (%s %.2f)" % (label, score)
    if label in ("1", "2", "3"):
        return "ok", "%sx" % label
    return "far", "%sx" % label


def popup_classes(img):
    out = []
    for y in POPUP_ROW_YS:
        c, t = read_map_class(img, y)
        if c == "empty":
            break
        try:
            n = read_map_number(img, y)           # two-digit number: 14 (Despair Dungeon) / 23 (Hero's Refuge) are never used
        except Exception:
            n = None
        if n in DUNGEON_BAD:
            c, t = "far", "dungeon %d" % n
        out.append((c, t))
    return out


def tile_level(img, x, y):
    """Reads the "+N" enhance label of an item slot. Returns (digit as text, score); only 5, 6 and 7 are known."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    reg = gray[y + 8: y + 32, x + 12: x + 30]
    best = (None, 0.0)
    for k, t in _LEVEL_TPL.items():
        if reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
            continue
        sc = float(cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED).max())
        if sc > best[1]:
            best = (k, sc)
    return best


# ---------- rows of the favorites list ----------

def find_star_rows(img):
    x0, x1 = STAR_X - 22, STAR_X + 22
    reg = img[LIST_TOP: LIST_BOTTOM, x0:x1].astype(int)
    b, g, r = reg[..., 0], reg[..., 1], reg[..., 2]
    mask = ((r > 190) & (g > 150) & (b < 140) & (r - b > 70)).astype(np.uint8)
    n, labels, stats, cen = cv2.connectedComponentsWithStats(mask)
    ys = []
    for i in range(1, n):
        if stats[i][4] >= 60:
            ys.append(int(cen[i][1]) + LIST_TOP)
    ys.sort()
    return ys


def row_signature(img, y):
    """The name text of a list row (grey picture, 40 rows high). Rows whose names differ by one letter
    ("... IV" / "... V") must NOT be taken for the same row."""
    return cv2.cvtColor(img[y - 20: y + 20, 95:330], cv2.COLOR_BGR2GRAY)


def same_row(sig_a, sig_b):
    if sig_a.shape != sig_b.shape or sig_a.shape[0] < 40 or sig_a[6:34].std() < 1e-3:
        return False
    # the row may sit a few pixels higher/lower than before, so slide the picture up and down
    score = float(cv2.matchTemplate(sig_b, sig_a[6:34], cv2.TM_CCOEFF_NORMED).max())
    return score > 0.97


# ---------- saved results (so a collection that was already read is not read again) ----------

CACHE_FILE = "fav_cache.json"
_CACHE = None


def _cache_load():
    global _CACHE
    if _CACHE is None:
        _CACHE = []
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                for e in json.load(f):
                    data = np.frombuffer(base64.b64decode(e["sig"]), np.uint8)
                    sig = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
                    if sig is not None:
                        _CACHE.append({"sig": sig, "tiles": [tuple(t) for t in e["tiles"]]})
        except Exception:
            pass
    return _CACHE


def cache_lookup(sig):
    for e in _cache_load():
        if same_row(sig, e["sig"]):
            return e["tiles"]
    return None


def cache_store(sig, tiles):
    cache = _cache_load()
    if any(same_row(sig, e["sig"]) for e in cache):
        return
    cache.append({"sig": sig, "tiles": list(tiles)})
    out = []
    for e in cache:
        ok, buf = cv2.imencode(".png", e["sig"])
        out.append({"sig": base64.b64encode(buf.tobytes()).decode(), "tiles": [list(t) for t in e["tiles"]]})
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


def tile_xs(img, y):
    """Item slots of a row: a slot has a small "+N" label at its lower right corner (or a busy picture)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    xs = []
    for x in TILE_XS:
        label = int((gray[y + 8: y + 28, x + 2: x + 30] > 85).sum())
        busy = float(gray[y - 24: y + 24, x - 26: x + 26].std())
        if label >= 4 or busy > 30:
            xs.append(x)
    return xs


# ---------- one item ----------

def popup_is_open(img):
    """A pop-up darkens the whole collection screen, including the tab labels at the top."""
    gray = cv2.cvtColor(img[95:125, 570:700], cv2.COLOR_BGR2GRAY)
    return float(np.percentile(gray, 95)) < 120


def close_popup(win):
    for _ in range(3):
        click_n(win, POPUP_CLOSE[0], POPUP_CLOSE[1], pause=0.9)
        if not popup_is_open(shot(win)):
            return True
    return False


def save_evidence(img, tag, classes, extra=""):
    """Saves a picture of the first rows of the source list with what the program read, so a person can check it."""
    os.makedirs("fav_check", exist_ok=True)
    crop = img[225:520, 577:980].copy()
    crop = cv2.copyMakeBorder(crop, 40, 0, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    read = " | ".join("%s:%s" % (c, t) for c, t in classes)
    cv2.putText(crop, (tag + " " + extra)[:60], (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    cv2.putText(crop, read[:60], (4, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    cv2.imwrite(os.path.join("fav_check", tag + ".png"), crop)


MAX_EXTRA_PAGES = 8


def more_rows(win, first_img, tag):
    """The pop-up shows about five rows. When it is full, scroll it and read the rows below as well,
    until the picture stops moving (= end of the list). Returns the extra (class, text) list."""
    extra = []
    prev = first_img
    for page in range(2, 2 + MAX_EXTRA_PAGES):
        pyautogui.moveTo(win.left + int(780 * win.width / NORM_W), win.top + int(420 * win.height / NORM_H))
        pyautogui.scroll(-2 * WHEEL_NOTCH)
        time.sleep(0.7)
        img = shot(win)
        if not popup_is_open(img):
            break
        diff = float(np.abs(img[225:575, 577:980].astype(np.int16) - prev[225:575, 577:980].astype(np.int16)).mean())
        if diff < 1.5:
            break                      # nothing moved: end of the list
        rows = popup_classes(img)
        save_evidence(img, "%s_p%d" % (tag, page), rows)
        extra += rows
        prev = img
    return extra


# ---------- dungeons that cost diamonds (14. Despair Dungeon / 23. Hero's Refuge): never usable with Nine ----------
DUNGEON_BAD = {14, 23}
DUNGEON_TAB = (882, 222)           # the "Dungeon" tab inside the item source pop-up (picture 1267x722)


def read_map_number(img, row_y):
    """The number before the period at the start of the map text of one pop-up row (two digits 1x..5x are read), or None."""
    x0, x1 = POPUP_NUM_X
    gl = segment(img, x0, row_y - 20, x1, row_y + 20)
    if not gl:
        return None
    digits, period = [], None
    for g in gl:
        if _is_digit_shape(g) and not (digits and g[0] - digits[-1][1] > 4):
            digits.append(g)
            continue
        if digits and _is_period(g) and abs(g[3] - digits[-1][3]) <= 1 and 0 <= g[0] - digits[-1][1] <= 5:
            period = g
        break
    if period is None or not digits or len(digits) > 2:
        return None
    vals = []
    for g in digits:
        label, score, second = classify_digit(img, g)
        if label is None or score < 0.75:
            return None
        vals.append(int(label))
    return vals[0] * 10 + vals[1] if len(vals) == 2 else vals[0]


def dungeon_check(win, tag="item"):
    """The item source pop-up is open (any tab). Looks at its Dungeon tab. Returns the bad dungeon number found
    (14 or 23) or None. Closes the pop-up."""
    click_n(win, DUNGEON_TAB[0], DUNGEON_TAB[1], pause=1.0)
    img = shot(win)
    nums = []
    for y in POPUP_ROW_YS:
        if segment(img, POPUP_NUM_X[0], y - 20, POPUP_NUM_X[1], y + 20) == []:
            break
        nums.append(read_map_number(img, y))
    try:
        os.makedirs("fav_check", exist_ok=True)
        cv2.imwrite("fav_check/dungeon_%s.png" % tag, img)
    except Exception:
        pass
    close_popup(win)
    print("   dungeon tab numbers: %s" % nums)
    for n in nums:
        if n in DUNGEON_BAD:
            return n
    return None


def check_item(win, X, Y, fh, tag="item"):
    click_n(win, X, Y, pause=0.8)
    img = shot(win)
    if not has_monster_link(img):
        click_n(win, LINK_CLICK[0], LINK_CLICK[1], pause=1.2)     # the first link (craft / dungeon / ...) opens the pop-up
        if popup_is_open(shot(win)):
            bad = dungeon_check(win, tag)
            if bad is not None:
                return "far", "dungeon %d" % bad
        return "none", "no monster source"
    click_n(win, LINK_CLICK[0], LINK_CLICK[1], pause=1.2)
    img = shot(win)
    if not popup_is_open(img):
        return "unknown", "pop-up did not open"
    classes = popup_classes(img)
    save_evidence(img, tag, classes)
    classes = classes[:1]            # only the FIRST hunting ground of the list counts
    close_popup(win)
    if not classes:
        return "unknown", "no rows read"
    kinds = [c for c, _ in classes]
    text = ", ".join(t for _, t in classes)
    if "ok" in kinds:
        return "ok", text
    if all(k == "far" for k in kinds):
        return "far", text
    return "unknown", text


# ---------- the whole run ----------

def evaluate_page(win, known, fh):
    img = shot(win)
    for y in find_star_rows(img):
        sig = row_signature(img, y)
        if any(same_row(sig, e["sig"]) for e in known):
            continue
        if len(known) >= MAX_ENTRIES:
            return False
        entry = {"sig": sig, "name": "row %d" % (len(known) + 1), "tiles": [], "decision": "keep"}
        os.makedirs("fav_check", exist_ok=True)
        cv2.imwrite("fav_check/row%02d_whole.png" % (len(known) + 1), img[y - 30: y + 30, 40:920])
        xs = tile_xs(img, y)
        has7 = False
        for X in xs:
            lv, lsc = tile_level(img, X, y)
            if lv is not None and lsc >= 0.6 and str(lv).isdigit() and int(lv) >= 7:
                has7 = True
        cached = None if (REMOVE_PLUS7 and has7) else cache_lookup(sig)
        if cached is not None:
            entry["tiles"] = list(cached)
            log("   row %d: sources already known (saved data): %s" % (len(known) + 1, [t[0] for t in cached]), fh)
            xs = []
        elif REMOVE_PLUS7 and has7:
            log("   row %d has a +7 item -> no need to look at the sources" % (len(known) + 1), fh)
            xs = []
        for X in xs:
            status, text = check_item(win, X, y, fh, tag="row%02d_x%d" % (len(known) + 1, X))
            entry["tiles"].append((status, text))
            log("   row %d item x=%d: %s (%s)" % (len(known) + 1, X, status, text), fh)
            img = shot(win)
            if status == "far" and ENTRY_RULE != "all_far":
                break                 # one item that does not fit is enough: stop looking, remove the star now
        statuses = [s for s, _ in entry["tiles"]]
        if cached is None and entry["tiles"] and all(s in ("ok", "far", "none") for s in statuses):
            cache_store(sig, entry["tiles"])        # remember it (only sure results are saved)
        if ENTRY_RULE == "all_far":
            far = bool(statuses) and all(s == "far" for s in statuses)
        else:
            far = "far" in statuses
        entry["decision"] = "unstar" if far else "keep"
        reason = "far map" if far else ""
        if REMOVE_PLUS7 and has7:
            entry["decision"] = "unstar"
            reason = (reason + " + " if reason else "") + "has a +7 item"
        known.append(entry)
        log("ROW %d: %s -> %s %s" % (len(known), statuses, entry["decision"], reason), fh)
        img = shot(win)
        if entry["decision"] == "unstar" and not DRY_RUN:
            # take the star away right now. The first click is sometimes only used up by closing the item
            # panel, so look again and click again (at most 3 times); no star found any more = done.
            gone = False
            for attempt in range(3):
                img2 = shot(win)
                hits = [y2 for y2 in find_star_rows(img2) if same_row(row_signature(img2, y2), sig)]
                if not hits:
                    gone = True
                    break
                click_n(win, STAR_X, hits[0], pause=1.0)
            if not gone:
                img2 = shot(win)
                gone = not any(same_row(row_signature(img2, y3), sig) for y3 in find_star_rows(img2))
            entry["removed"] = gone
            log("   -> star removed" if gone else "   -> could NOT remove the star (left as it is)", fh)
            return "again"           # the list moved up: look at this page again from the same place
    return True


def collect_all(win, fh):
    known = []
    go_to_top(win)
    guard = 0
    while guard < 120:
        guard += 1
        before = shot(win)
        ok = evaluate_page(win, known, fh)
        if ok == "again":
            continue
        if not ok:
            break
        scroll_list(win, -3)
        after = shot(win)
        if same_picture(before, after):
            break
    return known


def apply_unstars(win, known, fh):
    targets = [e for e in known if e["decision"] == "unstar" and not e.get("removed")]
    if not targets:
        return 0
    removed = 0
    go_to_top(win)
    guard = 0
    while guard < 60:
        guard += 1
        img = shot(win)
        hit = False
        for y in find_star_rows(img):
            sig = row_signature(img, y)
            if any(same_row(sig, e["sig"]) for e in targets):
                click_n(win, STAR_X, y, pause=0.9)
                removed += 1
                hit = True
                break
        if hit:
            continue
        before = img
        scroll_list(win, -3)
        if same_picture(before, shot(win)):
            break
    return removed


def main():
    win = find_game_window()
    if win is None:
        print("Game window not found.")
        return
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.5)
    fh = open("fav_report.txt", "w", encoding="utf-8")
    log("=== favorites cleanup (DRY_RUN=%s, max map %d, rule %s) ===" % (DRY_RUN, MAX_OK_MAP, ENTRY_RULE), fh)
    if not open_collection(win) or not open_tab(win, 4):
        log("Could not open the Favorites tab.", fh)
        return
    known = collect_all(win, fh)
    n_un = sum(1 for e in known if e["decision"] == "unstar")
    log("--- %d collections checked, %d would lose their star ---" % (len(known), n_un), fh)
    if DRY_RUN:
        log("DRY_RUN: nothing was changed. Set DRY_RUN = False to really remove the stars.", fh)
    else:
        removed = sum(1 for e in known if e.get("removed")) + apply_unstars(win, known, fh)
        log("Stars removed: %d" % removed, fh)
    fh.close()


if __name__ == "__main__":
    main()
