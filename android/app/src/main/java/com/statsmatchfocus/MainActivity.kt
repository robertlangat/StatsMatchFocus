package com.statsmatchfocus

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import androidx.navigation.navDeepLink
import com.statsmatchfocus.data.UserSettings
import com.statsmatchfocus.ui.explore.ExploreScreen
import com.statsmatchfocus.ui.foryou.ForYouScreen
import com.statsmatchfocus.ui.match.MatchScreen
import com.statsmatchfocus.ui.pages.CompetitionScreen
import com.statsmatchfocus.ui.pages.PlayerScreen
import com.statsmatchfocus.ui.pages.TeamScreen
import com.statsmatchfocus.ui.scores.ScoresScreen
import com.statsmatchfocus.ui.settings.SettingsScreen
import com.statsmatchfocus.ui.theme.StatsMatchFocusTheme

class MainActivity : ComponentActivity() {
    private var navController: NavHostController? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val graph = (application as SmfApplication).graph
        setContent {
            val settings by graph.settings.settings.collectAsStateWithLifecycle(initialValue = UserSettings())
            StatsMatchFocusTheme(settings.theme) {
                val nav = rememberNavController()
                navController = nav
                AppNavigation(nav)
            }
        }
    }

    // launchMode=singleTop: a notification tap while the app is open lands here.
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        navController?.handleDeepLink(intent)
    }
}

private data class TopLevel(val route: String, val label: String, val icon: Int)

private val topLevel = listOf(
    TopLevel("scores", "Scores", R.drawable.ic_nav_scores),
    TopLevel("explore", "Explore", R.drawable.ic_nav_explore),
    TopLevel("foryou", "For You", R.drawable.ic_nav_foryou),
    TopLevel("settings", "Settings", R.drawable.ic_nav_settings),
)

@Composable
fun AppNavigation(nav: NavHostController) {
    val backStack by nav.currentBackStackEntryAsState()
    val current = backStack?.destination?.route
    val openMatch: (String) -> Unit = { nav.navigate("match/$it") }
    val openTeam: (String) -> Unit = { nav.navigate("team/$it") }
    val openCompetition: (String) -> Unit = { nav.navigate("competition/$it") }
    val openPlayer: (String) -> Unit = { nav.navigate("player/$it") }
    val back: () -> Unit = { if (!nav.popBackStack()) nav.navigate("scores") }

    // The outer scaffold only owns the bottom bar; each screen's own scaffold
    // handles the status bar, so the outer one takes no window insets.
    Scaffold(
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        bottomBar = {
            if (topLevel.any { it.route == current }) {
                NavigationBar {
                    topLevel.forEach { dest ->
                        NavigationBarItem(
                            selected = current == dest.route,
                            onClick = {
                                nav.navigate(dest.route) {
                                    popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                    launchSingleTop = true
                                    restoreState = true
                                }
                            },
                            icon = { Icon(painterResource(dest.icon), contentDescription = null) },
                            label = { Text(dest.label) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        NavHost(nav, startDestination = "scores", modifier = Modifier.padding(padding).consumeWindowInsets(padding)) {
            composable("scores") { ScoresScreen(onOpenMatch = openMatch, onOpenCompetition = openCompetition) }
            composable("explore") { ExploreScreen(openCompetition, openTeam, openPlayer) }
            composable("foryou") {
                ForYouScreen(openTeam, openCompetition, openMatch, openPlayer) {
                    nav.navigate("explore") { launchSingleTop = true }
                }
            }
            composable("settings") { SettingsScreen() }
            composable(
                "match/{matchId}",
                arguments = listOf(navArgument("matchId") { type = NavType.StringType }),
                deepLinks = listOf(navDeepLink { uriPattern = "statsmatchfocus://match/{matchId}" }),
            ) { entry ->
                MatchScreen(entry.arguments?.getString("matchId").orEmpty(), back, openTeam, openCompetition)
            }
            composable("competition/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
                CompetitionScreen(entry.arguments?.getString("id").orEmpty(), back, openMatch, openTeam, openPlayer)
            }
            composable("team/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
                TeamScreen(entry.arguments?.getString("id").orEmpty(), back, openMatch, openPlayer, openTeam)
            }
            composable("player/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
                PlayerScreen(entry.arguments?.getString("id").orEmpty(), back, openMatch, openTeam)
            }
        }
    }
}
